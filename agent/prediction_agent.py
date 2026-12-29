#!/usr/bin/env python3
"""
Prediction Agent — the runner (paper). The model is prediction.py; the weekly
review that changes which rules bet and which model predicts is
prediction_review.py; the test behind it is prediction_backtest.py.

One run, every minute (np-job@prediction-agent):
  1. Ask Gamma for the football games starting 2 to 10.5 minutes from now, with
     their sibling events (exact score, more markets). One gameId, one game.
  2. For each game not predicted yet, read the real CLOB books of its 1X2,
     totals, BTTS and exact-score markets (POST /books), predict it with the
     active model version, and write the prediction.
  3. Ask every arm, active or shadow, which cells it would buy. Each is a
     position; an active arm under its daily cap also books a paper trade.
  4. In the 2 minutes before kick-off, read the bought tokens' books once more:
     Polymarket's own close, the agent's CLV.
  5. Settle positions on the CLOB `winner` flag of the token bought, and score
     finished predictions against the exact-score result.

No connection is held across a network call (db_txn): read, close, ask the
network, open again to write.

    python prediction_agent.py --seed             # create the arms (idempotent)
    python prediction_agent.py --once --dry-run   # one run, nothing written
    python prediction_agent.py --once             # what the timer runs
    python prediction_agent.py --settle           # settle + score only
    python prediction_agent.py --report           # each arm's record
"""
from __future__ import annotations

import argparse
import fcntl
import json
import logging
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

import psycopg2
import psycopg2.extras
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import db_txn  # noqa: E402
import lab_strategy_runner as lr  # noqa: E402
import prediction as pdx  # noqa: E402
import prediction_form as pf  # noqa: E402

log = logging.getLogger("prediction_agent")

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
DATABASE_URL = os.getenv("DATABASE_URL")
STRATEGY_NAME = "Prediction Agent"
LOCK = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".prediction_agent.lock")

ENTRY_LO_MIN, ENTRY_HI_MIN = 2.0, 10.5      # the backtest's entry window, to the minute
CLOSE_HI_MIN = 2.0
STAKE_UNITS = 1.0
FAMILIES = {"moneyline", "totals", "both_teams_to_score", "soccer_exact_score",
            "spreads", "soccer_team_totals"}
BOOK_CHUNK = 400
SETTLE_AFTER_MIN = 135                      # 90' + the break + stoppage, then ask
SETTLE_BATCH = 150
VOID_AFTER_D = 4

# The betting rules. Thresholds are the pre-registered ones of
# prediction_backtest.py; a variant moves one setting. The review promotes a
# variant only when it beats its base on the same games (prediction_review.py).
# Starting modes follow the backtest's pre-registered verdict (2026-12-09,
# docs/research_log.md H-EXACT-SCORE): on the test half every arm's yield was
# below zero (yes_value -7.4% on 228, no_value -6.6% on 5, headline -8.3% on
# 3,260 [-15.1, -0.8]), so all start in shadow: priced, settled, measured,
# never booked. The weekly review books an arm when its own record earns it.
ARMS: dict[str, tuple[str, dict, str]] = {
    "yes_value": ("Backs a score priced below the prediction",
                  {"side": "yes", "r_min": 0.10, "px_min": 0.02, "px_max": 0.50, "cap_game": 2}, "shadow"),
    "no_value": ("Bets against a score priced above the prediction",
                 {"side": "no", "r_min": 0.02, "px_min": 0.50, "px_max": 0.98, "cap_game": 2}, "shadow"),
    "headline": ("Backs the predicted score, every game (the Grok way)",
                 {"side": "yes", "rank": 1, "px_min": 0.0, "px_max": 1.0, "r_min": -1.0}, "shadow"),
    # The operator's correction (2026-12-09): a prediction is a probability for
    # every score, so every market of the game has a fair price, and the bet is
    # whichever market pays most over it: the result, a goal line, both teams
    # to score, a team's goals, a handicap or the exact score. One bet a game.
    # H-ALL-MARKETS in prediction_backtest.py is its test.
    "best": ("Bets the one market of the game that pays most over the prediction",
             {"type": "best", "predictor": "market", "r_min": 0.03, "px_min": 0.02, "px_max": 0.95},
             "shadow"),
    # The same, predicting the way Grok explained its call: from the teams'
    # form (prediction_form.py, Dixon-Coles on their league results), alone or
    # half and half with the prices. H-ALL-MARKETS, test half, games the form
    # model could read: prices -9.1% on 514 [-36, +21]; form -24.7% on 782
    # [-48, +0.2]; blend -22.1% on 773 [-42, -1]. Form predicted every market
    # worse than its own book (log loss: result 0.588 vs 0.570, goals 0.359 vs
    # 0.340, both score 0.700 vs 0.681). All three in shadow; the weekly review
    # also scores the three predictions against each other.
    "best_form": ("Bets the market that pays most over a prediction from the teams' form",
                  {"type": "best", "predictor": "form", "r_min": 0.03, "px_min": 0.02, "px_max": 0.95},
                  "shadow"),
    "best_blend": ("Bets the market that pays most over a prediction half from prices, half from form",
                   {"type": "best", "predictor": "blend", "r_min": 0.03, "px_min": 0.02, "px_max": 0.95},
                   "shadow"),
}
PREDICTOR_WORDS = {
    "market": "from the 1X2 and Over/Under 2.5 on Polymarket",
    "form": "from both teams' league results (goals scored and let in, home and away, recent games "
            "counting more)",
    "blend": "half from the 1X2 and Over/Under 2.5 on Polymarket, half from both teams' league results",
}
VARIANTS: dict[str, list[dict]] = {
    "yes_value": [{"r_min": 0.05}, {"r_min": 0.20}],
    "no_value": [{"r_min": 0.01}, {"r_min": 0.04}],
    "best": [{"r_min": 0.05}, {"r_min": 0.10}],
}


def variant_key(base: str, change: dict) -> str:
    return base + "@" + ",".join(f"{k}={change[k]}" for k in sorted(change))


def seed_arms() -> list[dict]:
    out = []
    for key, (label, params, mode) in ARMS.items():
        out.append({"key": key, "base_key": key, "label": label, "params": params, "mode": mode})
        for ch in VARIANTS.get(key, []):
            out.append({"key": variant_key(key, ch), "base_key": key,
                        "label": label + " (" + ", ".join(f"{k} {v}" for k, v in ch.items()) + ")",
                        "params": {**params, **ch}, "mode": "shadow"})
    return out


def picks(params: dict, pred: dict, mkts: Optional[list[dict]] = None,
          preds: Optional[dict] = None) -> list[dict]:
    """The bets an arm makes in a predicted game, best expected return first,
    only where the book passes the gate. Each pick is {cid, token, side, cell,
    kind, family, question, title, price}; side 'yes' is the market's first
    outcome, 'no' its second (Over/Under, a team's name: whichever is listed)."""
    a, b = pred["teams"]
    if params.get("type") == "best":
        p = (preds or {}).get(params.get("predictor", "market"), pred if params.get("predictor", "market")
                              == "market" else None)
        if p is None or not mkts:
            return []
        best = None
        for sd in pdx.price_all(p, mkts):
            if not sd["gate"] or not (params["px_min"] <= sd["ask"] <= params["px_max"]) \
                    or sd["r"] < params["r_min"]:
                continue
            if best is None or sd["r"] > best["r"]:
                best = sd
        if best is None:
            return []
        return [{"cid": best["cid"], "token": best["token"], "side": "yes" if best["outcome"] == 0 else "no",
                 "cell": best["label"], "kind": best["kind"], "family": best["family"],
                 "question": best["question"], "title": best["label"],
                 "price": {k: best[k] for k in ("q", "ask", "cost", "r", "gate", "depth_usd")}}]
    side = params["side"]
    cands = []
    for c in pred["cells"]:
        px = c.get(side)
        if not px or not px["gate"]:
            continue
        if "rank" in params:
            if c["rank"] != params["rank"]:
                continue
        elif not (params["px_min"] <= px["ask"] <= params["px_max"]) or px["r"] < params["r_min"]:
            continue
        score = f"{a} {c['label']} {b}" if c["kind"] != "other" else "Any other score"
        cands.append({"cid": c["cid"], "token": c["tok0"] if side == "yes" else c["tok1"], "side": side,
                      "cell": c["label"], "kind": c["kind"], "family": "soccer_exact_score",
                      "question": c["question"],
                      "title": f"{score} — Yes" if side == "yes" else f"{score} — No", "price": px})
    cands.sort(key=lambda p: -p["price"]["r"])
    cap = params.get("cap_game")
    return cands[:cap] if cap else cands


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _conn():
    """The transaction pooler: a one-shot job never holds one of the session
    pooler's 15 slots the daemons need."""
    return db_txn.connect(DATABASE_URL.replace(":5432/", ":6543/"))


# ── the network ──────────────────────────────────────────────────────────────

def _iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_games(session: requests.Session, now: datetime) -> dict[str, dict]:
    """{gameId: {title, slug, kickoff, league, events: [...]}} for the football
    games starting in the entry window. Siblings (exact score, more markets)
    share the gameId; the title is the moneyline event's."""
    params = {"tag_slug": "soccer", "closed": "false", "limit": 100,
              "order": "startTime", "ascending": "true",
              "start_time_min": _iso(now + timedelta(minutes=ENTRY_LO_MIN)),
              "start_time_max": _iso(now + timedelta(minutes=ENTRY_HI_MIN))}
    events: list[dict] = []
    for off in range(0, 1000, 100):
        r = session.get(f"{GAMMA}/events", params={**params, "offset": off}, timeout=30)
        r.raise_for_status()
        page = r.json()
        if not isinstance(page, list):
            raise RuntimeError(f"Gamma events answered {str(page)[:200]}")
        events += page
        if len(page) < 100:
            break
    games: dict[str, dict] = {}
    for e in events:
        gid = e.get("gameId")
        ko = _ts(e.get("startTime"))
        if not gid or ko is None:
            continue
        mins = (ko - now).total_seconds() / 60
        if not ENTRY_LO_MIN <= mins <= ENTRY_HI_MIN:
            continue
        g = games.setdefault(str(gid), {"game_id": str(gid), "kickoff": ko, "events": [],
                                        "title": None, "slug": None, "league": e.get("seriesSlug")})
        g["events"].append(e)
        types = {(m.get("sportsMarketType") or "") for m in e.get("markets") or []}
        if "moneyline" in types and " - " not in (e.get("title") or ""):
            g["title"], g["slug"] = e.get("title"), e.get("slug")
    return {k: g for k, g in games.items() if g["title"]}


def _ts(s) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00").replace(" ", "T"))
    except (TypeError, ValueError):
        return None


def _jl(v) -> list:
    if isinstance(v, list):
        return v
    try:
        out = json.loads(v or "[]")
        return out if isinstance(out, list) else []
    except (TypeError, ValueError):
        return []


def game_markets(g: dict) -> list[dict]:
    out = []
    for e in g["events"]:
        for m in e.get("markets") or []:
            fam = m.get("sportsMarketType")
            toks, outs = _jl(m.get("clobTokenIds")), _jl(m.get("outcomes"))
            if fam not in FAMILIES or len(toks) != 2 or len(outs) != 2 or m.get("closed"):
                continue
            out.append({"cid": m.get("conditionId"), "family": fam, "line": m.get("line"),
                        "question": m.get("question") or "", "outcomes": [str(o) for o in outs],
                        "tok0": str(toks[0]), "tok1": str(toks[1]), "book": None,
                        "event_slug": e.get("slug")})
    return out


def compact(b: dict) -> dict:
    """A CLOB book → best bid/ask, their sizes, and the dollars in the top
    three levels of each side (the recorder's shape, which the backtest read)."""
    def px(x):
        try:
            return float(x["price"])
        except (KeyError, TypeError, ValueError):
            return None
    bids = sorted([x for x in b.get("bids") or [] if px(x) is not None], key=lambda x: -px(x))
    asks = sorted([x for x in b.get("asks") or [] if px(x) is not None], key=px)
    usd = lambda side: round(sum(px(x) * float(x.get("size") or 0) for x in side[:3]), 2)  # noqa: E731
    return {"bid": px(bids[0]) if bids else None, "bid_size": float(bids[0].get("size") or 0) if bids else 0,
            "ask": px(asks[0]) if asks else None, "ask_size": float(asks[0].get("size") or 0) if asks else 0,
            "bid_usd3": usd(bids) if bids else 0.0, "ask_usd3": usd(asks) if asks else 0.0}


def read_books(session: requests.Session, tokens: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for i in range(0, len(tokens), BOOK_CHUNK):
        chunk = tokens[i:i + BOOK_CHUNK]
        try:
            r = session.post(f"{CLOB}/books", json=[{"token_id": t} for t in chunk], timeout=30)
            if r.status_code != 200:
                log.warning(f"[prediction] /books {r.status_code} for {len(chunk)} tokens")
                continue
            for b in r.json() or []:
                tok = str(b.get("asset_id") or "")
                if tok:
                    out[tok] = compact(b)
        except (requests.RequestException, ValueError) as exc:
            log.warning(f"[prediction] /books failed: {exc}")
    return out


def clob_winners(session: requests.Session, cid: str) -> Optional[dict]:
    """{'closed': bool, 'winners': {token: won} or None}; None if unreadable."""
    try:
        d = session.get(f"{CLOB}/markets/{cid}", timeout=15).json()
    except (requests.RequestException, ValueError):
        return None
    toks = d.get("tokens") or []
    winners = None
    if toks and any(t.get("winner") for t in toks):
        winners = {str(t.get("token_id")): bool(t.get("winner")) for t in toks}
    return {"closed": bool(d.get("closed")), "winners": winners}


# ── the database ─────────────────────────────────────────────────────────────

def strategy_id(conn) -> Optional[int]:
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM strategies WHERE name = %s", (STRATEGY_NAME,))
        row = cur.fetchone()
    return row[0] if row else None


def ensure_arms(conn) -> int:
    """Insert every arm of the code the table does not hold yet. Never changes
    an existing arm: its mode is the review's, its params are fixed."""
    added = 0
    with db_txn.atomic(conn):
        with conn.cursor() as cur:
            for a in seed_arms():
                cur.execute("""INSERT INTO prediction_arms (key, base_key, label, params, mode, note)
                               VALUES (%s, %s, %s, %s::jsonb, %s, %s)
                               ON CONFLICT (key) DO NOTHING""",
                            (a["key"], a["base_key"], a["label"], json.dumps(a["params"]), a["mode"],
                             "Started with the backtest's verdict." if a["base_key"] == a["key"]
                             else "A variant, watched in shadow from day one."))
                added += cur.rowcount
    return added


def load_state(conn) -> dict:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""SELECT a.*, (SELECT count(*) FROM prediction_positions p
                                     WHERE p.arm_id = a.id AND p.booked
                                       AND p.entered_at >= date_trunc('day', now())) AS booked_today
                         FROM prediction_arms a WHERE a.mode <> 'stopped' ORDER BY a.id""")
        arms = [dict(r) for r in cur.fetchall()]
        cur.execute("SELECT version, calib FROM prediction_models WHERE status = 'active' "
                    "ORDER BY version DESC LIMIT 1")
        row = cur.fetchone()
    return {"arms": arms, "model": dict(row) if row else {"version": 1, "calib": None}}


def known_games(conn, ids: list[str]) -> set[str]:
    if not ids:
        return set()
    with conn.cursor() as cur:
        cur.execute("SELECT game_id FROM prediction_games WHERE game_id = ANY(%s)", (ids,))
        return {r[0] for r in cur.fetchall()}


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def write_game(conn, sid: Optional[int], g: dict, pred: dict, state: dict, mkts: list[dict],
               preds: Optional[dict] = None) -> dict:
    """The prediction, its positions and their paper trades, in one transaction."""
    a, b = pred["teams"]
    exact_slug = next((m["event_slug"] for m in mkts if m["family"] == "soccer_exact_score"), None)
    cells = [{"cid": c["cid"], "label": c["label"], "kind": c["kind"], "rank": c["rank"],
              "q": round(c["q"], 5), "q_fit": round(c["q_fit"], 5),
              "yes": c["yes"] and {k: c["yes"][k] for k in ("ask", "r", "gate")},
              "no": c["no"] and {k: c["no"][k] for k in ("ask", "r", "gate")}} for c in pred["cells"]]
    inputs = {**pred["inputs"], "exact_slug": exact_slug, "model": pred["model"]}
    counts = defaultdict(int)
    with db_txn.atomic(conn):
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO prediction_games
                  (game_id, event_slug, title, team_a, team_b, league, kickoff, model_version,
                   lambda_a, lambda_b, rho, fit_rmse, inputs, p_a, p_draw, p_b, call, headline,
                   headline_q, cells)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s::jsonb)
                ON CONFLICT (game_id) DO NOTHING RETURNING id""",
                (g["game_id"], g["slug"], g["title"], a, b, g["league"], g["kickoff"],
                 state["model"]["version"], round(pred["la"], 3), round(pred["lb"], 3),
                 round(pred["rho"], 3), round(pred["rmse"], 5), json.dumps(inputs),
                 round(pred["p"]["a"], 4), round(pred["p"]["d"], 4), round(pred["p"]["b"], 4),
                 pred["call"], pred["headline"], round(pred["headline_q"], 4), json.dumps(cells)))
            row = cur.fetchone()
            if row is None:
                return {}
            game_ref = row[0]
            market_ids: dict[str, int] = {}
            for arm in state["arms"]:
                for pk in picks(arm["params"], pred, mkts, preds):
                    side, px = pk["side"], pk["price"]
                    book = arm["mode"] == "active" and sid is not None and arm["booked_today"] < arm["daily_cap"]
                    ptid = None
                    if book:
                        if pk["cid"] not in market_ids:
                            cur.execute("""
                                INSERT INTO pm_markets (platform, external_id, title, market_type,
                                                        resolution_time, status, raw_metadata, ingested_at)
                                VALUES ('polymarket', %s, %s, %s, %s, 'active', %s::jsonb, now())
                                ON CONFLICT (platform, external_id) DO UPDATE
                                   SET title = COALESCE(pm_markets.title, EXCLUDED.title)
                                RETURNING id""",
                                (pk["cid"], pk["question"], pk["family"], g["kickoff"],
                                 json.dumps({"agent": "prediction", "game_id": g["game_id"],
                                             "event": g["title"], "cell": pk["cell"]})))
                            market_ids[pk["cid"]] = cur.fetchone()[0]
                        outcome = f"{pk['title']} · {g['title']}"
                        odds = 1.0 / px["cost"]
                        who = arm["params"].get("predictor", "market")
                        pp = (preds or {}).get(who, pred)
                        m = pp["matrix"]
                        pa_, pd_, pb_ = (float(m[pdx.MARG > 0].sum()), float(m[pdx.MARG == 0].sum()),
                                         float(m[pdx.MARG < 0].sum()))
                        reasoning = (
                            f"Prediction Agent · {arm['label']}. Predicted {said(pp)}; {a} {_pct(pa_)}, draw "
                            f"{_pct(pd_)}, {b} {_pct(pb_)}, {PREDICTOR_WORDS.get(who, PREDICTOR_WORDS['market'])}, "
                            f"{(g['kickoff'] - now_utc()).total_seconds() / 60:.0f} "
                            f"min before kick-off (model v{state['model']['version']}). "
                            f"{pk['title']}: {_pct(px['q'])} by the model; bought at {px['ask']:.3f}, odds {odds:.2f} "
                            f"after the {pdx.FEE_RATE:.0%}·p(1−p) fee; expected {px['r'] * 100:+.0f}%. "
                            f"1u, PAPER.")
                        cur.execute("""
                            INSERT INTO paper_trades (strategy_id, market_id, outcome, entry_price, entry_odds,
                                                      stake_units, model_probability, expected_edge, reasoning,
                                                      confidence, pm_token_id, pm_live, placed_at)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'paper', %s, false, now()) RETURNING id""",
                            (sid, market_ids[pk["cid"]], outcome, px["ask"], round(odds, 4), STAKE_UNITS,
                             round(px["q"], 5), round(px["r"], 5), reasoning, pk["token"]))
                        ptid = cur.fetchone()[0]
                        arm["booked_today"] += 1
                    cur.execute("""
                        INSERT INTO prediction_positions
                          (arm_id, arm_key, booked, paper_trade_id, game_ref, kickoff, model_version,
                           condition_id, token_id, side, cell, kind, question, q, entry_price, cost, edge,
                           depth_usd, shares, stake)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (arm_id, game_ref, condition_id, side) DO NOTHING""",
                        (arm["id"], arm["key"], ptid is not None, ptid, game_ref, g["kickoff"],
                         state["model"]["version"], pk["cid"], pk["token"],
                         side, pk["cell"], pk["kind"], pk["question"], round(px["q"], 5), px["ask"],
                         round(px["cost"], 6), round(px["r"], 5), px["depth_usd"],
                         round(STAKE_UNITS / px["cost"], 6), STAKE_UNITS))
                    counts["booked" if ptid else "shadow"] += cur.rowcount
    return dict(counts)


# ── the form prediction ──────────────────────────────────────────────────────

def form_preds(g: dict, pred: dict, cache: dict) -> tuple[dict, dict]:
    """The form and blend predictions of a game, and a note for the record of
    what was read or why there is none. Only for a league of ours (Polymarket's
    tags, lab_strategy_runner.competition_code) whose ESPN feed confirms that
    the title's first team is at home: the form model knows home from away,
    and Polymarket's title order is not trusted for it."""
    ev = next((e for e in g["events"] if e.get("slug") == g["slug"]), None)
    code = lr.competition_code(ev) if ev else None
    if code is None:
        return {}, {"skip": "not a league the form model holds"}
    if code not in lr.ESPN_CODE:
        return {}, {"league": code, "skip": "no ESPN feed to confirm the home side"}
    a, b = pred["teams"]
    try:
        fixtures = lr.espn_around(code, g["kickoff"], cache.setdefault("espn", {}))
    except Exception as exc:                                    # noqa: BLE001 — a feed, never fatal
        return {}, {"league": code, "skip": f"ESPN failed: {str(exc)[:80]}"}
    side, fixture = lr.orientation(a, b, fixtures)
    if side != "same":
        return {}, {"league": code, "skip": "ESPN did not confirm the home side"}
    fits = cache.setdefault("fits", {})
    if code not in fits:
        conn = _conn()
        try:
            fits[code] = pf.league_fit(conn, code, pf.day_of(g["kickoff"]))
        finally:
            conn.close()
    fit = fits[code]
    if not fit:
        return {}, {"league": code, "skip": "too few results to fit the league"}
    lam = pf.lambdas_live(fit, fixture.home, fixture.away) or pf.lambdas_live(fit, a, b)
    if lam is None:
        return {}, {"league": code, "skip": "a team not found, or under 8 league games this year"}
    mix = pf.blend((pred["la"], pred["lb"], pred["rho"]), lam, 0.5)
    note = {"league": code, "la": round(lam[0], 3), "lb": round(lam[1], 3), "rho": round(lam[2], 3),
            "blend_la": round(mix[0], 3), "blend_lb": round(mix[1], 3)}
    return {"form": pf.with_matrix(pred, *lam), "blend": pf.with_matrix(pred, *mix)}, note


def said(p: dict) -> str:
    """A prediction's most likely score in words."""
    a, b = p["teams"]
    x, y, q = pf.top_score(p["matrix"])
    return f"{a} {x}-{y} {b} ({_pct(q)})"


# ── the run ──────────────────────────────────────────────────────────────────

def predict_new(session: requests.Session, dry_run: bool) -> dict:
    now = now_utc()
    games = fetch_games(session, now)
    if not games:
        return {"games": 0}
    conn = _conn()
    try:
        done = known_games(conn, list(games))
        state = load_state(conn)
        sid = strategy_id(conn)
    finally:
        conn.close()
    todo = {k: g for k, g in games.items() if k not in done}
    markets = {k: game_markets(g) for k, g in todo.items()}
    markets = {k: m for k, m in markets.items() if any(x["family"] == "soccer_exact_score" for x in m)}
    books = read_books(session, [x["tok0"] for m in markets.values() for x in m])
    out = {"games": len(games), "new": len(markets), "predicted": 0, "form": 0,
           "skipped": defaultdict(int), "booked": 0, "shadow": 0}
    cache: dict = {}
    for k, mkts in markets.items():
        for x in mkts:
            x["book"] = books.get(x["tok0"])
        g = todo[k]
        pred = pdx.predict(g["title"], mkts, calib=state["model"].get("calib"))
        if pred.get("skip"):
            out["skipped"][pred["skip"]] += 1
            continue
        out["predicted"] += 1
        try:
            more, note = form_preds(g, pred, cache)
        except Exception as exc:                                # noqa: BLE001 — never lose the game
            more, note = {}, {"skip": f"form failed: {str(exc)[:100]}"}
            log.warning(f"[prediction] form for {g['title']}: {exc}")
        preds = {"market": pred, **more}
        pred["inputs"]["form"] = note
        if more:
            out["form"] += 1
        if dry_run:
            arms_hit = {a["key"]: [p["cell"] + f" {p['price']['r']:+.0%}"
                                   for p in picks(a["params"], pred, mkts, preds)]
                        for a in state["arms"]}
            arms_hit = {k: v for k, v in arms_hit.items() if v}
            log.info(f"[prediction] DRY {g['title']}: {pred['headline']} ({_pct(pred['headline_q'])}), "
                     f"call {pred['call']}; form {said(more['form']) if more else note.get('skip')}; "
                     f"picks {arms_hit}")
            continue
        conn = _conn()
        try:
            c = write_game(conn, sid, g, pred, state, mkts, preds)
        finally:
            conn.close()
        out["booked"] += c.get("booked", 0)
        out["shadow"] += c.get("shadow", 0)
        log.info(f"[prediction] {g['title']}: {pred['headline']} ({_pct(pred['headline_q'])}), "
                 f"call {pred['call']}; form {said(more['form']) if more else note.get('skip')}; {c}")
    out["skipped"] = dict(out["skipped"])
    return out


def fill_closes(session: requests.Session) -> int:
    """Polymarket's mid on the bought token in the 2 minutes before kick-off."""
    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT DISTINCT token_id FROM prediction_positions
                            WHERE close_price IS NULL AND status = 'open'
                              AND kickoff > now() AND kickoff <= now() + make_interval(mins => %s)""",
                        (int(CLOSE_HI_MIN),))
            toks = [r[0] for r in cur.fetchall()]
    finally:
        conn.close()
    if not toks:
        return 0
    books = read_books(session, toks)
    mids = {}
    for t, b in books.items():
        m = pdx.mid(b, 0.10)
        if m is not None:
            mids[t] = round(m, 4)
    if not mids:
        return 0
    conn = _conn()
    n = 0
    try:
        with db_txn.atomic(conn):
            with conn.cursor() as cur:
                for t, m in mids.items():
                    cur.execute("""UPDATE prediction_positions
                                      SET close_price = %s, clv = round((%s / entry_price - 1)::numeric, 5)
                                    WHERE token_id = %s AND close_price IS NULL""", (m, m, t))
                    n += cur.rowcount
                    cur.execute("""UPDATE paper_trades pt SET pm_closing_price = %s, pm_closing_at = now(),
                                          pm_clv_source = 'clob_book',
                                          pm_clv = round((%s / pt.entry_price - 1)::numeric, 5)
                                     FROM prediction_positions p
                                    WHERE p.paper_trade_id = pt.id AND p.token_id = %s
                                      AND pt.pm_closing_price IS NULL""", (m, m, t))
    finally:
        conn.close()
    return n


def settle(session: requests.Session) -> int:
    """Pay out every open position whose market has a winner (the CLOB `winner`
    flag of the token bought, never "the first outcome"). Closed with no winner
    VOID_AFTER_D days after kick-off: void at 0.5 a share, the venue's 50-50."""
    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT condition_id, min(kickoff) FROM prediction_positions
                            WHERE status = 'open' AND kickoff < now() - make_interval(mins => %s)
                            GROUP BY condition_id ORDER BY 2 LIMIT %s""", (SETTLE_AFTER_MIN, SETTLE_BATCH))
            todo = cur.fetchall()
    finally:
        conn.close()
    if not todo:
        return 0
    answers = {cid: (clob_winners(session, cid), ko) for cid, ko in todo}
    n = 0
    now = now_utc()
    conn = _conn()
    try:
        for cid, (m, ko) in answers.items():
            if m is None:
                continue
            void = m["winners"] is None
            if void and not (m["closed"] and now - ko > timedelta(days=VOID_AFTER_D)):
                continue
            with db_txn.atomic(conn):
                with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                    cur.execute("""SELECT id, token_id, shares, stake, paper_trade_id FROM prediction_positions
                                    WHERE condition_id = %s AND status = 'open' FOR UPDATE""", (cid,))
                    rows = [dict(r) for r in cur.fetchall()]
                    for pos in rows:
                        if void:
                            status, payout = "void", float(pos["shares"]) * 0.5
                        elif pos["token_id"] in m["winners"]:
                            status = "settled"
                            payout = float(pos["shares"]) if m["winners"][pos["token_id"]] else 0.0
                        else:
                            continue
                        pl = payout - float(pos["stake"])
                        cur.execute("""UPDATE prediction_positions SET status = %s, settled_at = now(),
                                              payout = %s, pl = %s WHERE id = %s""",
                                    (status, round(payout, 6), round(pl, 6), pos["id"]))
                        if pos["paper_trade_id"]:
                            result = "void" if void else ("won" if payout > float(pos["stake"]) else "lost")
                            cur.execute("""UPDATE paper_trades SET result = %s, payout_units = %s,
                                                  resolved_at = now()
                                            WHERE id = %s AND result IS NULL""",
                                        (result, round(payout, 6), pos["paper_trade_id"]))
                        n += 1
    finally:
        conn.close()
    return n


def score_games(session: requests.Session) -> int:
    """After the game: which exact score won (Gamma's resolved exact-score
    event), whether the predicted result and score were right."""
    conn = _conn()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute("""SELECT id, title, team_a, team_b, call, headline, cells, inputs, kickoff
                             FROM prediction_games
                            WHERE settled_at IS NULL AND kickoff < now() - make_interval(mins => %s)
                            ORDER BY kickoff LIMIT 40""", (SETTLE_AFTER_MIN,))
            todo = [dict(r) for r in cur.fetchall()]
    finally:
        conn.close()
    done = []
    for g in todo:
        slug = (g["inputs"] or {}).get("exact_slug")
        if not slug:
            continue
        try:
            evs = session.get(f"{GAMMA}/events", params={"slug": slug}, timeout=20).json()
        except (requests.RequestException, ValueError):
            continue
        if not evs:
            continue
        won = None
        unresolved = False
        for m in evs[0].get("markets") or []:
            prices = _jl(m.get("outcomePrices"))
            outs = _jl(m.get("outcomes"))
            if len(prices) != 2 or outs[:1] != ["Yes"]:
                continue
            if prices[0] not in ("0", "1"):
                unresolved = True
                continue
            if prices[0] == "1":
                won = m.get("question") or ""
        if won is None:
            if not unresolved and now_utc() - g["kickoff"] > timedelta(days=VOID_AFTER_D):
                done.append((g["id"], "void", None, None))
            continue
        xy = pdx.cell_of(g["team_a"], g["team_b"], won)
        label = f"{xy[0]}-{xy[1]}" if xy else ("other" if won == pdx.OTHER_Q else None)
        if label is None:
            continue
        call_right = None
        if xy:
            res = g["team_a"] if xy[0] > xy[1] else g["team_b"] if xy[0] < xy[1] else "Draw"
            call_right = res == g["call"]
        head = g["headline"].replace(g["team_a"] + " ", "", 1).rsplit(" " + g["team_b"], 1)[0]
        done.append((g["id"], label, call_right, head == label))
    if not done:
        return 0
    conn = _conn()
    try:
        with db_txn.atomic(conn):
            with conn.cursor() as cur:
                for gid, label, call_right, head_right in done:
                    cur.execute("""UPDATE prediction_games SET result_label = %s, call_right = %s,
                                          headline_right = %s, settled_at = now()
                                    WHERE id = %s AND settled_at IS NULL""",
                                (label, call_right, head_right, gid))
    finally:
        conn.close()
    return len(done)


def report() -> None:
    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT a.key, a.mode, count(p.id), count(p.id) FILTER (WHERE p.status = 'settled'),
                                  coalesce(sum(p.pl) FILTER (WHERE p.status = 'settled'), 0),
                                  avg(p.clv)
                             FROM prediction_arms a LEFT JOIN prediction_positions p ON p.arm_id = a.id
                            GROUP BY a.id ORDER BY a.id""")
            for key, mode, n, s, pl, clv in cur.fetchall():
                y = f"{float(pl) / s * 100:+.1f}%" if s else "—"
                c = f"{float(clv) * 100:+.2f}%" if clv is not None else "—"
                print(f"{key:28s} {mode:7s} bets {n:5d} settled {s:5d} P&L {float(pl):+8.2f}u yield {y:>7s} CLV {c}")
            cur.execute("""SELECT count(*), count(*) FILTER (WHERE call_right), count(*) FILTER (WHERE headline_right),
                                  count(*) FILTER (WHERE call_right IS NOT NULL)
                             FROM prediction_games WHERE settled_at IS NOT NULL AND result_label <> 'void'""")
            n, cr, hr, cn = cur.fetchone()
            if n:
                print(f"predictions scored {n}: result right {cr}/{cn}, exact score right {hr}/{n}")
    finally:
        conn.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--seed", action="store_true")
    ap.add_argument("--settle", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", force=True)
    if not DATABASE_URL:
        log.error("DATABASE_URL missing")
        sys.exit(1)
    if a.report:
        report()
        return
    lock = open(LOCK, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log.info("[prediction] another run holds the lock")
        return
    session = requests.Session()
    if a.seed:
        conn = _conn()
        try:
            log.info(f"[prediction] arms added: {ensure_arms(conn)}")
        finally:
            conn.close()
        return
    if not a.settle:
        res = predict_new(session, a.dry_run)
        if res.get("games"):
            log.info(f"[prediction] {res}")
        if a.dry_run:
            return
        n = fill_closes(session)
        if n:
            log.info(f"[prediction] closes {n}")
    if a.settle or now_utc().minute % 10 == 0:
        s, g = settle(session), score_games(session)
        if s or g:
            log.info(f"[prediction] settled {s} positions, scored {g} games")


if __name__ == "__main__":
    main()
