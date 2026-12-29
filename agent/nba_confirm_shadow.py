"""
nba_confirm_shadow.py — H-NBA-CONFIRM: wait 30 minutes, then ask again. SHADOW.

NBA Every Game buys the moment DraftKings' line makes a Polymarket token look
cheap. On its first 359 bets the price it bought closed worse than it paid
(net CLV −3.3%), and where DraftKings could be read at both ends it was
DraftKings that moved back, not Polymarket that followed. So this arm waits:

  1. SIGNAL. The bet the agent placed, read from the database.
  2. WAIT. WAIT_MIN minutes.
  3. ASK AGAIN. The same token, priced by the agent's own functions and held to
     the agent's own gates, at its CLOB ask. Still an edge → `confirmed`, and
     that ask is the shadow's entry. Not an edge → `gone`, no bet.
  4. After `gone`, the agent's rule is run on the game again each cycle; a new
     edge is a new signal with its own wait. At most one shadow bet per game.

A signal nobody could judge by LATE_MIN (no line, no book, the job was down) is
`missed`, and one whose wait does not fit before tip-off is `too_late`. Both are
counted in the report and neither is a verdict on the edge.

⚠️ It must not be able to change the agent, so:
  * it is its own process with its own lock and timer. nba_agent.py is imported
    for its functions and is not modified;
  * it writes nba_confirm_signals and nba_confirm_readings (db/094), nothing else;
  * it never spends an Odds API credit: the agent's cache file is read, and
    fetch_odds is never called.

    python nba_confirm_shadow.py --once --dry-run   # real prices, nothing written
    python nba_confirm_shadow.py --once             # the timer's entry
    python nba_confirm_shadow.py --report
"""
from __future__ import annotations

import argparse
import fcntl
import logging
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from statistics import mean, stdev

import psycopg2.extras
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import db_txn                    # noqa: E402
import nba_agent as na           # noqa: E402
import pm_close                  # noqa: E402

log = logging.getLogger("nba_confirm")

RULE_VERSION = 1
WAIT_MIN = 30                 # fixed before the first row; other waits are exploratory
LATE_MIN = 60                 # not judged by then: missed
TARGET_N = 100                # shadow bets with a close before the verdict is read
OTHER_WAITS = (10, 15, 60, 120)
SETTLE_AFTER_H = 3
SETTLE_GIVE_UP_D = 14
CLOSE_GIVE_UP_D = 2           # history is asked again every cycle until then


# ── the rule ─────────────────────────────────────────────────────────────────

def judge(c: na.Cand, sh: na.Sharp | None, fresh: bool, mins: float,
          signal_at: datetime) -> tuple[str | None, str]:
    """('confirmed' | 'gone' | None, why) for a signal whose wait is over. None
    means this cycle cannot tell, so the next one asks again. `c` carries the
    CLOB's own quote (na.verify)."""
    if sh is None or not fresh or c.source not in na.EDGE_MIN:
        return None, "no fresh line for this market"
    if sh.snapshot_at <= signal_at:
        return None, "the line has not been read again since the signal"
    if c.ev > na.IMPLAUSIBLE_EV_PCT:
        return "gone", "edge too large to believe"
    if c.ask <= na.TAKER_MIN_ASK:
        return "gone", "odds over the agent's cap"
    if na.decide(c, fresh, mins) != "edge":
        return "gone", "edge below the threshold"
    if (c.depth_usd or 0) < na.STAKE_U * na.UNIT_USD:
        return None, "too little for sale at the ask"
    return "confirmed", "edge still there"


def best_edge(cands: list[na.Cand], fresh: bool, mins: float) -> na.Cand | None:
    """The bet nba_agent.run_once would place on this board, or None. Kept equal
    to it by tests/test_nba_confirm_shadow.py, which runs both on one board."""
    sane = [c for c in na.verify(cands)
            if c.ev <= na.IMPLAUSIBLE_EV_PCT and c.ask > na.TAKER_MIN_ASK]
    best = max(sane, key=lambda c: c.ev) if sane else None
    if na.decide(best, fresh, mins) != "edge" \
            or (best.depth_usd or 0) < na.STAKE_U * na.UNIT_USD:
        return None
    return best


@dataclass
class Plan:
    """What one cycle writes for one game."""
    new: list = field(default_factory=list)          # signal rows to insert, in order
    decided: list = field(default_factory=list)      # (seq, status, reason, cand | None)
    readings: list = field(default_factory=list)     # (seq, row)


def _signal(g: na.Game, seq: int, source: str, **kw) -> dict:
    return {"rule_version": RULE_VERSION, "game_slug": g.slug, "kickoff": g.kickoff,
            "home_team": g.home, "away_team": g.away, "seq": seq, "source": source,
            "paper_trade_id": None, "status": "waiting", **kw}


def _read(sig: dict, quotes: dict, by_token: dict, now: datetime, mins: float) -> dict | None:
    """This cycle's price of a watched token, one book request per token."""
    tok = sig["token_id"]
    if tok not in quotes:
        c = by_token.get(tok)
        if c is not None:
            hit = na.verify([c])
            quotes[tok] = {"bid": c.bid, "ask": c.ask, "depth": c.depth_usd, "cand": c} if hit else None
        else:                                     # outside the gates: the book, no fair value
            b = na.fetch_book(tok)
            quotes[tok] = {"bid": b["bid"], "ask": b["ask"], "depth": b["ask_depth_usd"],
                           "cand": None} if b else None
    q = quotes[tok]
    if q is None:
        return None
    c = q["cand"]
    priced = c is not None and c.source in na.EDGE_MIN
    return {"observed_at": now, "minutes_to_ko": round(mins, 1),
            "minutes_since": round((now - sig["signal_at"]).total_seconds() / 60, 1),
            "pm_bid": q["bid"], "pm_ask": q["ask"], "ask_depth_usd": q["depth"],
            "fair": round(c.fair, 5) if priced else None,
            "fair_raw": round(c.fair_raw, 5) if priced else None,
            "fair_source": c.source if priced else None,
            "ev_pct": round(c.ev, 3) if priced and c.ev > -99 else None}


def step(g: na.Game, bet: dict, sigs: list[dict], sh: na.Sharp | None, fresh: bool,
         now: datetime) -> Plan:
    """One game, one cycle. Reads books, writes nothing."""
    plan = Plan()
    mins = (g.kickoff - now).total_seconds() / 60
    sigs = [dict(s) for s in sigs]
    if not sigs:
        first = _signal(g, 1, "agent", **bet)
        plan.new.append(first)
        sigs.append(first)
    cands = na.candidates(g, sh)
    by_token = {c.token_id: c for c in cands}
    quotes: dict = {}
    cur = sigs[-1]

    if cur["status"] == "waiting":
        age = (now - cur["signal_at"]).total_seconds() / 60
        if age > LATE_MIN:
            cur["status"] = "missed"
            plan.decided.append((cur["seq"], "missed", f"not judged by {LATE_MIN} minutes", None))
        elif age >= WAIT_MIN:
            r = _read(cur, quotes, by_token, now, mins)
            c = by_token.get(cur["token_id"])
            if r is None:
                verdict, why = None, "no two-sided book"
            elif c is None:
                verdict, why = None, "outside the agent's spread or liquidity gate"
            else:
                verdict, why = judge(c, sh, fresh, mins, cur["signal_at"])
            if verdict:
                cur["status"] = verdict
                plan.decided.append((cur["seq"], verdict, why, c))
            else:
                log.info(f"  {g.title}: cannot judge yet ({why}), {age:.0f} min after the signal")

    if cur["status"] == "gone" and mins > WAIT_MIN and sh is not None:
        nxt = best_edge(cands, fresh, mins)
        if nxt is not None:
            row = _signal(g, cur["seq"] + 1, "shadow", market_type=nxt.family, line=nxt.line,
                          side=nxt.side, condition_id=nxt.condition_id, token_id=nxt.token_id,
                          signal_at=now, signal_ask=nxt.ask, signal_fair=round(nxt.fair, 5),
                          signal_fair_raw=round(nxt.fair_raw, 5), signal_source=nxt.source,
                          signal_ev=round(nxt.ev, 3))
            plan.new.append(row)
            sigs.append(row)

    # The agent's own token is followed to tip-off whatever happened to it: that
    # is the comparison. A later signal is followed while it is alive.
    for s in sigs:
        if s["seq"] == 1 or (s is sigs[-1] and s["status"] in ("waiting", "confirmed")):
            r = _read(s, quotes, by_token, now, mins)
            if r:
                plan.readings.append((s["seq"], r))
    return plan


# ── the database: two tables, and reads ──────────────────────────────────────

def _conn():
    # 6543, the transaction pooler: the session pooler's 15 slots are the daemons'.
    return db_txn.connect(na.DATABASE_URL.replace(":5432/", ":6543/"))


def _rows(conn, sql: str, args=None) -> list[dict]:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, args)
        return [dict(r) for r in cur.fetchall()]


def installed(conn) -> bool:
    return _rows(conn, "SELECT to_regclass('public.nba_confirm_signals') IS NOT NULL AS ok")[0]["ok"]


def agent_bets(conn, slugs: list[str]) -> dict[str, dict]:
    """The agent's bet on each game, as a signal. Side and line come from the
    chosen candidate: pm_markets.raw_metadata is shared with the maker arm."""
    rows = _rows(conn, """
        SELECT c.game_slug, pt.id AS paper_trade_id, c.market_type, c.line, c.side, c.condition_id,
               pt.pm_token_id AS token_id, pt.placed_at AS signal_at,
               pt.entry_price::float AS signal_ask, c.fair::float AS signal_fair,
               c.fair_raw::float AS signal_fair_raw, c.fair_source AS signal_source,
               c.ev_pct::float AS signal_ev
          FROM strategies s
          JOIN paper_trades pt ON pt.strategy_id = s.id
          JOIN nba_candidates c ON c.paper_trade_id = pt.id AND c.chosen
         WHERE s.name = %s AND pt.placed_at > now() - interval '3 days'
           AND c.game_slug = ANY(%s)
         ORDER BY pt.id""", (na.STRATEGY_NAME, slugs))
    return {r.pop("game_slug"): r for r in rows}


def signals_of(conn, slugs: list[str]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in _rows(conn, """SELECT id, game_slug, seq, status, token_id, signal_at
                              FROM nba_confirm_signals WHERE game_slug = ANY(%s)
                             ORDER BY game_slug, seq""", (slugs,)):
        out.setdefault(r["game_slug"], []).append(r)
    return out


SIGNAL_COLS = ("rule_version", "game_slug", "kickoff", "home_team", "away_team", "seq", "source",
               "paper_trade_id", "market_type", "line", "side", "condition_id", "token_id",
               "signal_at", "signal_ask", "signal_fair", "signal_fair_raw", "signal_source",
               "signal_ev")
READING_COLS = ("observed_at", "minutes_since", "minutes_to_ko", "pm_bid", "pm_ask",
                "ask_depth_usd", "fair", "fair_raw", "fair_source", "ev_pct")


def write_plan(conn, slug: str, plan: Plan) -> None:
    """All of a game's cycle, or none of it. No network in here."""
    with db_txn.atomic(conn):
        with conn.cursor() as cur:
            for s in plan.new:
                cur.execute(f"""INSERT INTO nba_confirm_signals ({', '.join(SIGNAL_COLS)})
                                VALUES ({', '.join(['%s'] * len(SIGNAL_COLS))})""",
                            [s[k] for k in SIGNAL_COLS])
            for seq, status, why, c in plan.decided:
                cur.execute("""UPDATE nba_confirm_signals
                                  SET status = %s, status_reason = %s, decided_at = now(),
                                      confirm_bid = %s, confirm_ask = %s, confirm_depth_usd = %s,
                                      confirm_fair = %s, confirm_fair_raw = %s, confirm_source = %s,
                                      confirm_ev = %s
                                WHERE game_slug = %s AND seq = %s AND status = 'waiting'""",
                            (status, why, *((c.bid, c.ask, c.depth_usd, round(c.fair, 5),
                                             round(c.fair_raw, 5), c.source, round(c.ev, 3))
                                            if c else (None,) * 7), slug, seq))
            for seq, r in plan.readings:
                cur.execute(f"""INSERT INTO nba_confirm_readings (signal_id, {', '.join(READING_COLS)})
                                SELECT id, {', '.join(['%s'] * len(READING_COLS))}
                                  FROM nba_confirm_signals WHERE game_slug = %s AND seq = %s""",
                            [*(r[k] for k in READING_COLS), slug, seq])


def expire(conn, now: datetime) -> int:
    """A signal still waiting at tip-off: too late if its wait did not fit."""
    with conn.cursor() as cur:
        cur.execute("""UPDATE nba_confirm_signals
                          SET status = CASE WHEN signal_at + make_interval(mins => %s) >= kickoff
                                            THEN 'too_late' ELSE 'missed' END,
                              status_reason = 'still waiting at tip-off', decided_at = now()
                        WHERE status = 'waiting' AND kickoff <= %s""", (WAIT_MIN, now))
        return cur.rowcount


# ── the cycle ────────────────────────────────────────────────────────────────

def run_once(dry_run: bool = False) -> None:
    now = datetime.now(timezone.utc)
    conn = _conn()
    ready = installed(conn)
    if not ready and not dry_run:
        log.error("nba_confirm_signals does not exist: apply db/094 first")
        return
    if not dry_run:
        n = expire(conn, now)
        if n:
            log.info(f"{n} signals were still waiting at tip-off")
    listed = [g for g in na.fetch_pm_games(now)
              if g.kickoff <= now + timedelta(minutes=na.HORIZON_MIN)]
    slugs = [g.slug for g in listed]
    bets = agent_bets(conn, slugs) if slugs else {}
    games = [g for g in listed if g.slug in bets]        # only what the agent has bet
    if not games:
        log.info(f"{len(listed)} games listed, none bet by the agent yet")
        return
    state = signals_of(conn, slugs) if ready else {}
    dk_cache = na.espn_dk_cache(na.espn_schedule(games), now)
    cache = na.load_cache()                              # the agent's file, never refreshed here
    age = (now - cache["fetched_at_dt"]).total_seconds() / 60 if cache else None

    tally: dict[str, int] = {}
    for g in games:
        try:                                             # one bad game never stops the rest
            mins = (g.kickoff - now).total_seconds() / 60
            req = na.required_age_min(mins)
            sh, fresh = na.pick_reference(na.sharp_for(g, cache) if cache else None, age,
                                          na.sharp_for(g, dk_cache) if dk_cache else None,
                                          req + 5 if req is not None else None)
            plan = step(g, bets[g.slug], state.get(g.slug, []), sh, fresh, now)
            if dry_run:
                _explain(g, bets[g.slug], plan, sh, fresh, now)
            else:
                write_plan(conn, g.slug, plan)
            for seq, status, why, c in plan.decided:
                tally[status] = tally.get(status, 0) + 1
                log.info(f"  {g.title} signal {seq}: {status.upper()}, {why}"
                         + (f" (ask {c.ask:.3f}, EV {c.ev:+.2f}%)" if c else ""))
            for s in plan.new:
                log.info(f"  {g.title} signal {s['seq']} ({s['source']}): {s['side']} "
                         f"{s['line'] if s['line'] is not None else 'ML'} @ {float(s['signal_ask']):.3f}")
        except Exception:                                # noqa: BLE001
            log.exception(f"  {g.slug} failed this cycle; the others carry on")
    log.info(f"{len(games)} games followed · " + (" · ".join(f"{v} {k}" for k, v in sorted(tally.items()))
                                                  or "nothing decided this cycle")
             + (" · DRY RUN, nothing written" if dry_run else ""))


def _explain(g, bet, plan, sh, fresh, now) -> None:
    """Dry run: what the agent's bet looks like now, whatever its age."""
    r = next((r for seq, r in plan.readings if seq == 1), None)
    age = (now - bet["signal_at"]).total_seconds() / 60
    then = f"@ {1 / bet['signal_ask']:.2f} EV {bet['signal_ev']:+.1f}%, {age:.0f} min ago"
    if r is None:
        log.info(f"  {g.title}: {then} · no book now")
        return
    ev = f"EV {r['ev_pct']:+.1f}% ({r['fair_source']})" if r["ev_pct"] is not None else "no fair value"
    passes = r["ev_pct"] is not None and fresh and r["ev_pct"] >= na.EDGE_MIN[r["fair_source"]] \
        and r["pm_ask"] > na.TAKER_MIN_ASK
    log.info(f"  {g.title}: {then} · now @ {1 / r['pm_ask']:.2f} {ev} · "
             f"{'still an edge' if passes else 'no longer an edge'}")


# ── close and result ─────────────────────────────────────────────────────────

def verdict_of(market: dict) -> dict[str, float] | None:
    """{token: payout per share} once the CLOB names a winner, or 50-50."""
    toks = market.get("tokens") or []
    if any(t.get("winner") for t in toks):
        return {str(t["token_id"]): 1.0 if t.get("winner") else 0.0 for t in toks}
    if market.get("closed") and toks and all(abs((na._f(t.get("price")) or 0) - 0.5) < 0.01 for t in toks):
        return {str(t["token_id"]): 0.5 for t in toks}
    return None


def settle() -> int:
    conn = _conn()
    if not installed(conn):
        return 0
    # The close: the last reading inside the agent's own close window, else history.
    todo = _rows(conn, """
        SELECT s.id, s.token_id, s.kickoff, r.pm_bid::float AS bid, r.pm_ask::float AS ask,
               r.fair_raw::float AS fair_raw
          FROM nba_confirm_signals s
          LEFT JOIN LATERAL (SELECT pm_bid, pm_ask, fair_raw FROM nba_confirm_readings r
                              WHERE r.signal_id = s.id AND r.observed_at <= s.kickoff
                                AND r.observed_at >= s.kickoff - make_interval(mins => %s)
                              ORDER BY r.observed_at DESC LIMIT 1) r ON true
         WHERE s.close_pm IS NULL AND s.kickoff < now() - make_interval(mins => %s)
           AND s.kickoff > now() - make_interval(days => %s)""",
                 (na.CLOSE_MIN, pm_close.SETTLE_LAG_MIN, CLOSE_GIVE_UP_D))
    closes = 0
    for t in todo:
        mid, src = pm_close.mid_of({"bid": t["bid"], "ask": t["ask"]}), "clob_book"
        if mid is None:
            try:
                hit = pm_close.close_from_history(t["token_id"], int(t["kickoff"].timestamp()))
            except Exception as exc:                     # noqa: BLE001
                log.warning(f"  close of signal #{t['id']}: {type(exc).__name__}")
                hit = None
            if hit is None:
                continue
            mid, src = hit[1], "prices_history_1m"
        with conn.cursor() as cur:
            cur.execute("""UPDATE nba_confirm_signals SET close_pm = %s, close_pm_source = %s, close_ref = %s
                            WHERE id = %s AND close_pm IS NULL""",
                        (round(mid, 4), src, t["fair_raw"], t["id"]))
        closes += 1

    pending = _rows(conn, """
        SELECT id, token_id, condition_id FROM nba_confirm_signals
         WHERE payout IS NULL AND kickoff < now() - make_interval(hours => %s)
           AND kickoff > now() - make_interval(days => %s)""", (SETTLE_AFTER_H, SETTLE_GIVE_UP_D))
    seen: dict[str, dict | None] = {}
    n = 0
    for p in pending:
        cid = p["condition_id"]
        if cid not in seen:
            try:
                seen[cid] = verdict_of(requests.get(f"{na.CLOB}/markets/{cid}", timeout=10).json())
            except Exception as exc:                     # noqa: BLE001
                log.warning(f"  result of {cid[:12]}: {type(exc).__name__}, asked again next cycle")
                seen[cid] = None
        v = seen[cid]
        if not v or p["token_id"] not in v:
            continue
        with conn.cursor() as cur:
            cur.execute("""UPDATE nba_confirm_signals SET payout = %s, settled_at = now()
                            WHERE id = %s AND payout IS NULL""", (v[p["token_id"]], p["id"]))
        n += 1
    if todo or pending:
        log.info(f"{closes} of {len(todo)} closes found, {n} of {len(pending)} signals settled")
    return n


# ── the report ───────────────────────────────────────────────────────────────

def net_clv(close: float, ask: float) -> float:
    """% of stake: the close over the price paid, less the taker fee."""
    return 100.0 * (close / ask - na.cost_per_share(ask) / ask)


def interval(xs: list[float]) -> tuple[float, float] | None:
    """(mean, half-width of the 95% interval), or None under two values."""
    return (mean(xs), 1.96 * stdev(xs) / len(xs) ** 0.5) if len(xs) > 1 else None


def verdict(xs: list[float]) -> str:
    """The pre-registered reading of the primary measure (db/094): on the first
    100 shadow bets by tip-off, then on the first 200, never on whatever n the
    report happens to be run at."""
    if len(xs) < TARGET_N:
        return f"still collecting: {len(xs)} of {TARGET_N} shadow bets"
    n = 2 * TARGET_N if len(xs) >= 2 * TARGET_N else TARGET_N
    m, h = interval(xs[:n])
    on = f"on the first {n} ({m:+.2f}% ±{h:.2f})"
    if m - h > 0:
        return f"PASSES {on}: waiting finds an edge after the fee"
    if m + h < 0:
        return f"FAILS {on}: waiting does not fix the agent"
    return f"UNDECIDED {on}: read again at {2 * TARGET_N}" if n == TARGET_N \
        else f"NOT SHOWN {on}: the interval still crosses zero"


def _line(label: str, xs: list[float], unit: str = "%") -> str:
    iv = interval(xs)
    return f"  {label:<46} n={len(xs):<4} " + (f"{iv[0]:+6.2f}{unit} ±{iv[1]:.2f}" if iv else "-")


def other_wait(readings: list[dict], wait: int) -> dict | None:
    """The first reading `wait` minutes on, if the agent would still have bought it."""
    r = next((r for r in readings if wait <= r["minutes_since"] <= wait + 30), None)
    if r is None or r["ev_pct"] is None or r["pm_ask"] is None or r["pm_ask"] <= na.TAKER_MIN_ASK:
        return None
    return r if na.EDGE_MIN[r["fair_source"]] <= r["ev_pct"] <= na.IMPLAUSIBLE_EV_PCT else None


def report() -> None:
    conn = _conn()
    if not installed(conn):
        print("db/094 is not applied: there is nothing to report")
        return
    S = _rows(conn, """SELECT id, seq, source, status, signal_ask::float, confirm_ask::float,
                              confirm_bid::float, close_pm::float, payout::float, kickoff, decided_at
                         FROM nba_confirm_signals WHERE rule_version = %s ORDER BY kickoff, seq""",
              (RULE_VERSION,))
    R: dict[int, list[dict]] = {}
    for r in _rows(conn, """SELECT r.signal_id, r.observed_at, r.minutes_since::float, r.pm_bid::float,
                                   r.pm_ask::float, r.fair_source, r.ev_pct::float
                              FROM nba_confirm_readings r JOIN nba_confirm_signals s ON s.id = r.signal_id
                             WHERE s.rule_version = %s ORDER BY r.signal_id, r.observed_at""",
                   (RULE_VERSION,)):
        R.setdefault(r["signal_id"], []).append(r)
    first = [s for s in S if s["seq"] == 1]
    count = lambda rows, st: sum(s["status"] == st for s in rows)            # noqa: E731
    print(f"H-NBA-CONFIRM, rule v{RULE_VERSION}: the agent's bets looked at again after {WAIT_MIN} minutes")
    for label, rows in (("the agent's bets", first), ("later signals", [s for s in S if s["seq"] > 1])):
        print(f"  {label}: {len(rows)} · " + " · ".join(
            f"{count(rows, st)} {st}" for st in ("confirmed", "gone", "missed", "too_late", "waiting")))

    bets = [s for s in S if s["status"] == "confirmed" and s["close_pm"] is not None]
    clv = [net_clv(s["close_pm"], s["confirm_ask"]) for s in bets]
    print("\nPRIMARY: net CLV after the fee")
    print(_line("shadow bets, at the price 30 min later", clv))
    print(f"  → {verdict(clv)}")

    print("\nSECONDARY")
    closed = [s for s in first if s["close_pm"] is not None]
    print(_line("the agent on the same nights, at its price", [net_clv(s["close_pm"], s["signal_ask"]) for s in closed
                                                               if s["status"] in ("confirmed", "gone")]))
    for st in ("confirmed", "gone"):
        print(_line(f"  of those, {st}", [net_clv(s["close_pm"], s["signal_ask"]) for s in closed if s["status"] == st]))
    paid = [100 * (s["confirm_ask"] / s["signal_ask"] - 1) for s in first if s["status"] == "confirmed"]
    print(_line("price paid for waiting (+ is dearer)", paid))
    # A bid at the confirmation's best bid, 5-minute readings: the ask reaching it
    # is a certain fill; the best bid dropping under it is a likely one.
    for name, hit in (("ask came to the bid", lambda r, b: r["pm_ask"] is not None and r["pm_ask"] <= b),
                      ("or the bid was taken out", lambda r, b: (r["pm_ask"] is not None and r["pm_ask"] <= b)
                       or (r["pm_bid"] is not None and r["pm_bid"] < b))):
        got = [100 * (s["close_pm"] / s["confirm_bid"] - 1) for s in bets if s["confirm_bid"]
               and any(r["observed_at"] > s["decided_at"] and hit(r, s["confirm_bid"]) for r in R.get(s["id"], []))]
        print(_line(f"bid instead, no fee: {name}", got))
    pl = [100 * (s["payout"] / s["confirm_ask"] - na.cost_per_share(s["confirm_ask"]) / s["confirm_ask"])
          for s in bets if s["payout"] is not None]
    print(_line("shadow P&L per bet, net", pl) + "   a record, not a result")

    print("\nEXPLORATORY, never a verdict: the same rule with another wait")
    for w in OTHER_WAITS:
        hits = [(s, other_wait(R.get(s["id"], []), w)) for s in closed]
        print(_line(f"{w} minutes", [net_clv(s["close_pm"], r["pm_ask"]) for s, r in hits if r]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--once", action="store_true", help="one cycle, then settle")
    ap.add_argument("--dry-run", action="store_true", help="real prices, nothing written")
    ap.add_argument("--settle", action="store_true")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [nba-confirm] %(message)s",
                        datefmt="%Y-%m-%d %H:%M:%S", force=True)
    if args.report:
        report()
        return
    lock = open(os.path.join(HERE, ".nba_confirm.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log.info("another nba_confirm_shadow run holds the lock, exiting")
        return
    if args.settle:
        settle()
        return
    run_once(dry_run=args.dry_run)
    if not args.dry_run:
        settle()


if __name__ == "__main__":
    main()
