#!/usr/bin/env python3
"""
Prediction Agent — the weekly review. Every Monday the agent reads its own
predictions and bets, and changes how it predicts and how it bets. The rules
are fixed here, in advance; nothing else may change the agent: no LLM, no
hand-picked winner.

WHAT IT READS
-------------
Every finished game it predicted (prediction_games: every cell's probability
and what happened) and every settled bet of every arm, booked or shadow.

1. HOW GOOD WERE THE PREDICTIONS
   Over the last 7 days and over everything: how often the predicted result and
   the predicted score were right, the probability it gave the score that
   happened, and its log loss on every exact-score cell against the exact-score
   book's own price (the crowd that bought Grok's 2-1). A model that predicts
   worse than the book it bets against has nothing to bet with; the review says
   so in words.

2. A BETTER MODEL, ONLY ON EVIDENCE
   It fits a calibration on top of the score model, on every finished game
   before the last 7 days:  q' = sigmoid(slope · logit q + shift[kind]),
   kind = home-side win, away-side win, draw, any other score. Then it scores
   the active model and the candidate on the last 7 days, which the candidate
   never saw. The candidate becomes the next model version only when
     - 300+ games went into the fit and 100+ into the test week, and
     - its log loss on the test week beats the active model's with a 90%
       interval (bootstrap over games) wholly above zero.
   The new version is refitted on everything and predicts from the next run.
   Bets record the version that made them, so each version keeps its record.

3. WHICH BETS RUN (the arms), as the Price Reader's review does it
  stop      An active arm with 50+ settled bets whose 90% interval on yield
            (bootstrap over games) is wholly below zero stops booking. It keeps
            running in shadow, so the evidence keeps coming.
  promote   A shadow variant replaces its group's active arm when both have
            100+ settled bets since the variant began, its yield is above zero,
            and it beats the active arm by more than 1.645 standard errors of
            the difference over the same days.
  resume    With no active arm in a group, a shadow arm comes back when its
            record since it was last moved has 100+ bets and a 90% interval
            wholly above zero.
  An arm moved in the last 13 days is not moved again.

Every change is written with its reason; the week's diary goes to
prediction_reviews.

    python prediction_review.py --dry-run    # what it would change, nothing written
    python prediction_review.py              # the weekly run (np-prediction-review.timer)
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
import psycopg2
import psycopg2.extras
from scipy.optimize import minimize

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import db_txn  # noqa: E402
import prediction as pdx  # noqa: E402

log = logging.getLogger("prediction_review")

DATABASE_URL = os.getenv("DATABASE_URL")

STOP_MIN_N = 50
PROMOTE_MIN_N = 100
RESUME_MIN_N = 100
COOLDOWN_D = 13
TEST_DAYS = 7
CALIB_MIN_FIT_GAMES = 300
CALIB_MIN_TEST_GAMES = 100
KINDS = ("a", "b", "draw", "other")
CLIP = 1e-4
B = 2000


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# ── statistics ───────────────────────────────────────────────────────────────

def record(rows: list[dict], seed: int = 11) -> dict:
    """n, P&L, yield and a 90% interval by bootstrap over games (bets on one
    game are one opinion, not independent)."""
    n = len(rows)
    pl = sum(float(r["pl"]) for r in rows)
    st = sum(float(r["stake"]) for r in rows)
    out = {"n": n, "pl": round(pl, 3), "yield": (pl / st) if st else None, "lo90": None, "hi90": None,
           "games": len({r["game_ref"] for r in rows})}
    if out["games"] >= 5:
        by = defaultdict(lambda: [0.0, 0.0])
        for r in rows:
            by[r["game_ref"]][0] += float(r["pl"])
            by[r["game_ref"]][1] += float(r["stake"])
        v = np.array(list(by.values()))
        rng = np.random.default_rng(seed)
        idx = rng.integers(0, len(v), (B, len(v)))
        ys = v[idx, 0].sum(1) / v[idx, 1].sum(1)
        out["lo90"], out["hi90"] = (float(x) for x in np.percentile(ys, [5, 95]))
    return out


def daily_margin(var_rows: list[dict], base_rows: list[dict]) -> Optional[dict]:
    """Mean over days on which both bet of (variant yield − base yield), its
    standard error, and the number of days."""
    def by_day(rows):
        d = defaultdict(lambda: [0.0, 0.0])
        for r in rows:
            k = r["kickoff"].date()
            d[k][0] += float(r["pl"])
            d[k][1] += float(r["stake"])
        return {k: v[0] / v[1] for k, v in d.items() if v[1]}
    a, b = by_day(var_rows), by_day(base_rows)
    days = sorted(set(a) & set(b))
    if len(days) < 5:
        return None
    diff = np.array([a[d] - b[d] for d in days])
    se = float(diff.std(ddof=1) / math.sqrt(len(diff)))
    return {"margin": float(diff.mean()), "se": se, "days": len(days)}


def _logit(q):
    q = np.clip(q, CLIP, 1 - CLIP)
    return np.log(q / (1 - q))


def calibrated(q: np.ndarray, kind: np.ndarray, calib: Optional[dict]) -> np.ndarray:
    if not calib:
        return np.clip(q, CLIP, 1 - CLIP)
    shift = np.array([float(calib.get("shift", {}).get(k, 0.0)) for k in kind])
    z = _logit(q) * float(calib.get("slope", 1.0)) + shift
    return np.clip(1 / (1 + np.exp(-z)), CLIP, 1 - CLIP)


def cell_ll(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def fit_calib(q: np.ndarray, kind: np.ndarray, y: np.ndarray) -> dict:
    ks = np.array([KINDS.index(k) for k in kind])
    x0 = np.array([1.0, 0.0, 0.0, 0.0, 0.0])

    def loss(x):
        z = _logit(q) * x[0] + x[1:][ks]
        p = np.clip(1 / (1 + np.exp(-z)), CLIP, 1 - CLIP)
        return cell_ll(p, y).mean()
    r = minimize(loss, x0, method="Nelder-Mead", options={"maxiter": 4000, "xatol": 1e-5, "fatol": 1e-8})
    return {"slope": round(float(r.x[0]), 5), "shift": {k: round(float(r.x[1 + i]), 5) for i, k in enumerate(KINDS)}}


def cells_frame(games: list[dict]) -> dict:
    """Every exact-score cell of every finished game as arrays: the fit's
    probability, its kind, whether it happened, the book's own mid (normalised
    over the game's cells), and the game it belongs to."""
    q, kind, y, book, gid, when = [], [], [], [], [], []
    for g in games:
        res = g["result_label"]
        cells = g["cells"] or []
        mids = []
        for c in cells:
            yes = c.get("yes") or {}
            no = c.get("no") or {}
            if yes.get("ask") is not None and no.get("ask") is not None:
                mids.append((yes["ask"] + (1 - no["ask"])) / 2)
            else:
                mids.append(None)
        tot = sum(m for m in mids if m is not None)
        for c, m in zip(cells, mids):
            hit = (res == "other") if c["kind"] == "other" else (c["label"] == res)
            q.append(float(c.get("q_fit", c["q"])))
            kind.append(c["kind"])
            y.append(1.0 if hit else 0.0)
            book.append((m / tot) if (m is not None and tot > 0) else np.nan)
            gid.append(g["id"])
            when.append(g["kickoff"])
    return {"q": np.array(q), "kind": np.array(kind), "y": np.array(y), "book": np.array(book),
            "gid": np.array(gid), "when": np.array(when)}


def game_boot(values: np.ndarray, gids: np.ndarray, seed: int = 5) -> tuple[float, float, float]:
    """Mean per game of a per-cell quantity summed over the game's cells, and
    a 90% interval by bootstrap over games."""
    uniq, inv = np.unique(gids, return_inverse=True)
    per = np.bincount(inv, weights=values, minlength=len(uniq))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(per), (B, len(per)))
    ms = per[idx].mean(1)
    lo, hi = np.percentile(ms, [5, 95])
    return float(per.mean()), float(lo), float(hi)


# ── the three reads ──────────────────────────────────────────────────────────

def read_predictions(games: list[dict], since: datetime) -> dict:
    def summ(gs):
        scored = [g for g in gs if g["result_label"] and g["result_label"] != "void"]
        calls = [g for g in scored if g["call_right"] is not None]
        if not scored:
            return {"games": 0}
        f = cells_frame(scored)
        ok = ~np.isnan(f["book"])
        p_hit = [float(c.get("q_fit", c["q"])) for g in scored for c in g["cells"]
                 if ((g["result_label"] == "other") if c["kind"] == "other" else c["label"] == g["result_label"])]
        out = {"games": len(scored),
               "result_right": sum(1 for g in calls if g["call_right"]), "result_n": len(calls),
               "score_right": sum(1 for g in scored if g["headline_right"]),
               "avg_q_actual": round(float(np.mean(p_hit)), 4) if p_hit else None}
        if ok.sum():
            m = cell_ll(np.clip(f["q"][ok], CLIP, 1 - CLIP), f["y"][ok])
            k = cell_ll(np.clip(f["book"][ok], CLIP, 1 - CLIP), f["y"][ok])
            d, lo, hi = game_boot(k - m, f["gid"][ok])
            out.update(ll_model=round(float(m.mean()), 5), ll_book=round(float(k.mean()), 5),
                       beats_book_per_game=round(d, 5), beats_book_lo90=round(lo, 5),
                       beats_book_hi90=round(hi, 5))
        return out
    return {"week": summ([g for g in games if g["kickoff"] >= since]), "all": summ(games)}


def score_ll(la: float, lb: float, rho: float, result: str, listed: list[str]) -> Optional[float]:
    """−log of the probability a score distribution gave the score that
    happened; "other" is the mass off the listed cells."""
    m = pdx.dc_matrix(la, lb, rho)
    if result == "other":
        cells = [tuple(int(v) for v in c.split("-")) for c in listed]
        q = 1.0 - sum(m[x, y] for x, y in cells if x <= pdx.MAXG and y <= pdx.MAXG)
    else:
        try:
            x, y = (int(v) for v in result.split("-"))
        except ValueError:
            return None
        if x > pdx.MAXG or y > pdx.MAXG:
            return None
        q = m[x, y]
    return -math.log(min(max(float(q), CLIP), 1 - CLIP))


def read_predictors(games: list[dict], since: datetime) -> dict:
    """The three ways of predicting, scored on the same games: the score that
    happened, by log loss (lower is better). Prices = the fit to Polymarket's
    1X2 and O/U 2.5; form = the teams' league results; blend = half each.
    Only games the form model could read, so the three are comparable."""
    def summ(gs):
        rows = []
        for g in gs:
            f = (g.get("inputs") or {}).get("form") or {}
            if "la" not in f or not g["result_label"] or g["result_label"] == "void":
                continue
            listed = [c["label"] for c in g["cells"] if c["kind"] != "other"]
            ll = {"prices": score_ll(float(g["lambda_a"]), float(g["lambda_b"]), float(g["rho"]),
                                     g["result_label"], listed),
                  "form": score_ll(f["la"], f["lb"], f["rho"], g["result_label"], listed),
                  "blend": score_ll(f["blend_la"], f["blend_lb"], float(g["rho"]), g["result_label"], listed)}
            if None not in ll.values():
                rows.append((g["id"], ll))
        if not rows:
            return {"games": 0}
        gid = np.array([r[0] for r in rows])
        out = {"games": len(rows)}
        for k in ("prices", "form", "blend"):
            out[f"ll_{k}"] = round(float(np.mean([r[1][k] for r in rows])), 5)
        for k in ("form", "blend"):
            d, lo, hi = game_boot(np.array([r[1]["prices"] - r[1][k] for r in rows]), gid)
            out[f"{k}_beats_prices"] = round(d, 5)
            out[f"{k}_lo90"], out[f"{k}_hi90"] = round(lo, 5), round(hi, 5)
        return out
    return {"week": summ([g for g in games if g["kickoff"] >= since]), "all": summ(games)}


def read_model(games: list[dict], active: dict, since: datetime) -> dict:
    scored = [g for g in games if g["result_label"] and g["result_label"] != "void"]
    fit_g = [g for g in scored if g["kickoff"] < since]
    test_g = [g for g in scored if g["kickoff"] >= since]
    out = {"fit_games": len(fit_g), "test_games": len(test_g), "adopt": False}
    if len(fit_g) < CALIB_MIN_FIT_GAMES or len(test_g) < CALIB_MIN_TEST_GAMES:
        out["why"] = (f"not enough finished games yet to test a better model "
                      f"({len(fit_g)} to fit of {CALIB_MIN_FIT_GAMES}, {len(test_g)} to test of "
                      f"{CALIB_MIN_TEST_GAMES})")
        return out
    f, t = cells_frame(fit_g), cells_frame(test_g)
    cand = fit_calib(f["q"], f["kind"], f["y"])
    cur_p = calibrated(t["q"], t["kind"], active.get("calib"))
    new_p = calibrated(t["q"], t["kind"], cand)
    gain = cell_ll(cur_p, t["y"]) - cell_ll(new_p, t["y"])
    d, lo, hi = game_boot(gain, t["gid"])
    out.update(candidate=cand, gain_per_game=round(d, 5), gain_lo90=round(lo, 5), gain_hi90=round(hi, 5))
    if lo > 0:
        allf = cells_frame(scored)
        out["adopt"] = True
        out["calib"] = fit_calib(allf["q"], allf["kind"], allf["y"])
        out["why"] = (f"the calibrated model predicted the last {TEST_DAYS} days better than v{active['version']} "
                      f"on games it never saw: log loss {d:+.4f} a game, 90% interval [{lo:+.4f}, {hi:+.4f}]")
    else:
        out["why"] = (f"a calibration fitted on {len(fit_g)} games did not beat v{active['version']} on the last "
                      f"{TEST_DAYS} days ({d:+.4f} a game, 90% interval [{lo:+.4f}, {hi:+.4f}]); "
                      f"v{active['version']} stays")
    return out


def decide_arms(arms: list[dict], positions: list[dict], now: datetime) -> tuple[list[dict], dict]:
    settled = [p for p in positions if p["status"] == "settled"]
    by_arm = defaultdict(list)
    for p in settled:
        by_arm[p["arm_id"]].append(p)
    recs = {a["id"]: record(by_arm[a["id"]]) for a in arms}
    changes = []

    def can_move(a):
        return now - a["mode_since"] >= timedelta(days=COOLDOWN_D)

    groups = defaultdict(list)
    for a in arms:
        groups[a["base_key"]].append(a)
    for base, members in groups.items():
        active = [a for a in members if a["mode"] == "active"]
        for a in active:
            r = recs[a["id"]]
            if can_move(a) and r["n"] >= STOP_MIN_N and r["hi90"] is not None and r["hi90"] < 0:
                changes.append({"arm": a["key"], "id": a["id"], "to": "shadow",
                                "why": f"{r['n']} bets, yield {r['yield'] * 100:+.1f}%, 90% interval "
                                       f"[{r['lo90'] * 100:+.1f}%, {r['hi90'] * 100:+.1f}%] wholly below zero"})
        moved = {c["id"] for c in changes}
        still = [a for a in active if a["id"] not in moved]
        if still:
            cur = still[0]
            for v in members:
                if v["mode"] != "shadow" or not can_move(v) or not can_move(cur):
                    continue
                vr = [p for p in by_arm[v["id"]] if p["entered_at"] >= v["created_at"]]
                br = [p for p in by_arm[cur["id"]] if p["entered_at"] >= v["created_at"]]
                rv, rb = record(vr), record(br)
                if rv["n"] < PROMOTE_MIN_N or rb["n"] < PROMOTE_MIN_N or not rv["yield"] or rv["yield"] <= 0:
                    continue
                dm = daily_margin(vr, br)
                if dm and dm["se"] > 0 and dm["margin"] > 1.645 * dm["se"]:
                    changes.append({"arm": v["key"], "id": v["id"], "to": "active",
                                    "why": f"beat {cur['key']} by {dm['margin'] * 100:+.1f}pp a day over "
                                           f"{dm['days']} days (SE {dm['se'] * 100:.1f}pp), {rv['n']} bets "
                                           f"at {rv['yield'] * 100:+.1f}%"})
                    changes.append({"arm": cur["key"], "id": cur["id"], "to": "shadow",
                                    "why": f"replaced by {v['key']}"})
                    break
        else:
            for a in members:
                if a["mode"] != "shadow" or not can_move(a):
                    continue
                r = record([p for p in by_arm[a["id"]] if p["entered_at"] >= a["mode_since"]])
                if r["n"] >= RESUME_MIN_N and r["lo90"] is not None and r["lo90"] > 0:
                    changes.append({"arm": a["key"], "id": a["id"], "to": "active",
                                    "why": f"{r['n']} bets in shadow at {r['yield'] * 100:+.1f}%, 90% interval "
                                           f"[{r['lo90'] * 100:+.1f}%, {r['hi90'] * 100:+.1f}%] wholly above zero"})
                    break
    return changes, recs


def diary(pred: dict, model: dict, arms: list[dict], recs: dict, changes: list[dict],
          who: Optional[dict] = None) -> str:
    w, al = pred["week"], pred["all"]
    lines = []
    if w.get("games"):
        lines.append(f"This week it predicted {w['games']} games: the result right in {w['result_right']} of "
                     f"{w['result_n']}, the exact score in {w['score_right']}. It gave the score that happened "
                     f"{w['avg_q_actual'] * 100:.1f}% on average.")
        if w.get("ll_model") is not None:
            better = w["beats_book_lo90"] > 0
            worse = w["beats_book_hi90"] < 0
            lines.append("Against the exact-score books it bets on, its probabilities were "
                         + ("better, with an interval above zero." if better else
                            "worse: the books knew something the main lines did not." if worse else
                            "neither clearly better nor worse."))
    else:
        lines.append("No finished games this week.")
    if al.get("games"):
        lines.append(f"Since it started: {al['games']} games, result right {al['result_right']}/{al['result_n']}, "
                     f"exact score right {al['score_right']}.")
    for span, words in (("all", "Since it started"), ):
        r = (who or {}).get(span) or {}
        if r.get("games"):
            def verdict(k):
                if r[f"{k}_lo90"] > 0:
                    return "better than the prices"
                if r[f"{k}_hi90"] < 0:
                    return "worse than the prices"
                return "neither clearly better nor worse than the prices"
            lines.append(f"{words}, on the {r['games']} games the form model could read, reading the teams' form "
                         f"predicted the scores {verdict('form')}, and half form, half prices "
                         f"{verdict('blend')} (log loss {r['ll_prices']:.3f} prices, {r['ll_form']:.3f} form, "
                         f"{r['ll_blend']:.3f} half and half).")
    lines.append(("New model: " if model.get("adopt") else "Model: ") + model["why"] + ".")
    act = [a for a in arms if a["mode"] == "active"]
    for a in act:
        r = recs[a["id"]]
        if r["n"]:
            ci = (f", 90% interval [{r['lo90'] * 100:+.1f}%, {r['hi90'] * 100:+.1f}%]"
                  if r["lo90"] is not None else "")
            lines.append(f"{a['label']}: {r['n']} bets, {r['pl']:+.2f}u, yield {r['yield'] * 100:+.1f}%{ci}"
                         + (" — under 200 settled bets, a record, not a result." if r["n"] < 200 else "."))
    for c in changes:
        lines.append(f"{c['arm']} → {c['to']}: {c['why']}.")
    if not changes:
        lines.append("No bet rule changed: nothing met the evidence a change needs.")
    return " ".join(lines)


# ── the database ─────────────────────────────────────────────────────────────

def _conn():
    return db_txn.connect(DATABASE_URL.replace(":5432/", ":6543/"))


def load(conn) -> dict:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT * FROM prediction_arms ORDER BY id")
        arms = [dict(r) for r in cur.fetchall()]
        cur.execute("""SELECT id, arm_id, game_ref, kickoff, entered_at, status, stake, pl
                         FROM prediction_positions WHERE status <> 'open'""")
        positions = [dict(r) for r in cur.fetchall()]
        cur.execute("""SELECT id, kickoff, cells, result_label, call_right, headline_right,
                              lambda_a, lambda_b, rho, inputs
                         FROM prediction_games WHERE settled_at IS NOT NULL""")
        games = [dict(r) for r in cur.fetchall()]
        cur.execute("SELECT version, calib FROM prediction_models WHERE status = 'active' "
                    "ORDER BY version DESC LIMIT 1")
        active = dict(cur.fetchone() or {"version": 1, "calib": None})
    return {"arms": arms, "positions": positions, "games": games, "active": active}


def run(dry_run: bool = False) -> str:
    now = now_utc()
    since = now - timedelta(days=TEST_DAYS)
    conn = _conn()
    try:
        d = load(conn)
    finally:
        conn.close()
    pred = read_predictions(d["games"], since)
    model = read_model(d["games"], d["active"], since)
    changes, recs = decide_arms(d["arms"], d["positions"], now)
    who = read_predictors(d["games"], since)
    pred["predictors"] = who
    summary = diary(pred, model, d["arms"], recs, changes, who)
    log.info(f"[prediction_review] {summary}")
    if dry_run:
        print(json.dumps({"predictions": pred, "model": {k: v for k, v in model.items()},
                          "changes": changes}, indent=1, default=str))
        return summary
    arms_json = {a["key"]: {"mode": a["mode"], **{k: v for k, v in recs[a["id"]].items()}} for a in d["arms"]}
    conn = _conn()
    try:
        with db_txn.atomic(conn):
            with conn.cursor() as cur:
                for c in changes:
                    cur.execute("""UPDATE prediction_arms SET mode = %s, mode_since = now(),
                                          note = %s WHERE id = %s""", (c["to"], c["why"], c["id"]))
                if model.get("adopt"):
                    cur.execute("SELECT coalesce(max(version), 0) + 1 FROM prediction_models")
                    v = cur.fetchone()[0]
                    first = min((g["kickoff"] for g in d["games"]), default=now)
                    cur.execute("UPDATE prediction_models SET status = 'retired' WHERE status = 'active'")
                    cur.execute("""INSERT INTO prediction_models (version, status, calib, fitted_from, fitted_to,
                                                                  evidence, why)
                                   VALUES (%s, 'active', %s::jsonb, %s, %s, %s::jsonb, %s)""",
                                (v, json.dumps(model["calib"]), first.date(), now.date(),
                                 json.dumps({k: model[k] for k in ("gain_per_game", "gain_lo90", "gain_hi90",
                                                                     "fit_games", "test_games")}),
                                 model["why"]))
                    model["new_version"] = v
                cur.execute("""INSERT INTO prediction_reviews (review_date, summary, predictions, arms, model, changes)
                               VALUES (%s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb)
                               ON CONFLICT (review_date) DO UPDATE
                                  SET summary = EXCLUDED.summary, predictions = EXCLUDED.predictions,
                                      arms = EXCLUDED.arms, model = EXCLUDED.model,
                                      changes = EXCLUDED.changes, created_at = now()""",
                            (now.date(), summary, json.dumps(pred), json.dumps(arms_json, default=str),
                             json.dumps(model, default=str), json.dumps(changes)))
    finally:
        conn.close()
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if not DATABASE_URL:
        log.error("DATABASE_URL missing")
        return 1
    run(a.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
