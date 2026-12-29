#!/usr/bin/env python3
"""
H-BOOK-JUMP: follow the order book's own jump. Pre-registered 2026-11-27 in
docs/research_log.md, before any test data existed.

WHY
---
H-GOAL-RACE's first reading: Polymarket's sports websocket announces a goal a
median 105 s after its own book has made half the move (27 of 27 goals). So
the score feed cannot trigger anything fast, and the fastest public signal is
the book itself. The in-play wallets that kept winning buy while the book is
still repricing (reports/wallet_ideas_2026-11-27.md). This asks whether
following the first jump, a second and a bit late, still catches enough of
the rest of the move to pay the spread and two fees.

THE RULE (as registered; the operational details below were fixed before the test data was read)
-----------------------------------------------------------------------------------------------
- Data. Discovery: 2026-11-27. Test: the race tape from 2026-11-28 on, every
  game the recorder followed (goal_race_recorder.py).
- Trigger. A moneyline Yes token's best bid rises >= JUMP within WINDOW_S, in
  play: after kick-off, and before the sports feed first says the game ended.
  The rise is measured from the lowest best bid of the last WINDOW_S at a
  moment when the book was two-sided with a spread <= MAX_SPREAD, so a book
  refilling after kick-off (the CLOB clears it) or a stub bid is not a jump.
  At most one trigger per token per COOLDOWN_S.
- Entry. The best ask ENTRY_S after the trigger: the 1 s every soccer market
  holds a marketable order, plus our send time. Only if the spread then is
  <= MAX_SPREAD and the ask is <= MAX_ASK.
- Exit. The best bid EXIT_S after the entry. If the book has no bid then, the
  first bid within the next 60 s. With none, the trade is worth 0.
- Costs. The taker fee FEE_RATE * p * (1 - p) a share, on both legs.
- Return. Net per $1 staked = (bid_out - fee(bid_out) - ask_in - fee(ask_in)) / ask_in.
  Times are the exchange's own (`ts`).
- Verdict. Mean net return with a 95% CI from a 2,000-draw bootstrap over games.
  It is read on the test days in date order, up to and including the first
  complete UTC day at which the running total reaches MIN_TRADES trades in
  MIN_GAMES games. Later days are reported as a further out-of-sample look and
  never overturn it.
  - PASS: the CI's lower bound > 0.
  - FAIL: the CI's upper bound < 0.
  - INCONCLUSIVE: anything else.
  - Before that day: not enough data yet.
  A day still being recorded is counted but its returns are not shown.
- Secondary (described, never the verdict):
  - exits at +30 s and +5 min, and held to the result;
  - whether a goal message (the late feed) came within 3 minutes after the
    trigger, and whether it was for the triggered side;
  - whether the best ask held $50, i.e. whether a $50 order would have filled.

    python book_jump_test.py --root data/race_tape               # every day there
    python book_jump_test.py --root DIR --days 2026-11-27 --out rows.json

Results for "held to the result" need outcomes.jsonl.gz in each day, written by
`python goal_race_recorder.py --settle --root DIR`.
"""
from __future__ import annotations

import argparse
import gzip
import heapq
import json
import os
import random
import re
import zlib
from collections import defaultdict, deque
from datetime import datetime, timezone

from goal_race_report import Book, MARKET_FILE, SPORTS_FILE, fee, iter_rows, parse_score, read_meta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "data", "race_tape")

DISCOVERY = {"2026-11-27"}
JUMP = 0.08
WINDOW_S = 10.0
COOLDOWN_S = 600.0
ENTRY_S = 1.3
EXIT_S = 120.0
SECONDARY_EXITS = {"x30": 30.0, "x300": 300.0}
MAX_SPREAD = 0.05
MAX_ASK = 0.90
NO_BID_WAIT_S = 60.0
GOAL_AFTER_S = 180.0
FILL_USD = 50.0
MIN_TRADES, MIN_GAMES = 200, 50


def _ko(x) -> float | None:
    if not x:
        return None
    s = str(x).strip().replace(" ", "T").replace("Z", "+00:00")
    if len(s) > 3 and s[-3] in "+-" and s[-2:].isdigit():
        s += ":00"
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def read_outcomes(d: str) -> dict:
    """cid -> 1 if token 0 won, 0 if it lost (goal_race_recorder.py --settle)."""
    out = {}
    p = os.path.join(d, "outcomes.jsonl.gz")
    if os.path.exists(p):
        with gzip.open(p, "rt") as f:
            try:
                for line in f:
                    if line.strip():
                        r = json.loads(line)
                        out[r["cid"]] = r["win0"]
            except (EOFError, zlib.error, ValueError, KeyError):
                pass
    return out


def pre_scan(d: str) -> tuple[list, dict]:
    """One pass over the market files for what is not a book row: the sports
    messages that 11-27's first hours kept there, and the recorder's notes of the
    games it stopped following ({game: [when]})."""
    sp, dropped = [], defaultdict(list)
    for line in iter_lines(d):
        if line.startswith('{"i":'):
            continue
        if '"k":"sp"' in line or '"gone"' in line:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("k") == "sp":
                sp.append(r)
            for g in r.get("gone") or []:
                dropped[g].append(r.get("rt", 0) / 1000.0)
    return sp, dropped


def goals_by_game(d: str, extra_sp: list | None = None) -> tuple[dict, dict]:
    """From the sports messages: {game: [(rt s, scorer name)]} for every one-goal
    rise of the score, and {game: when the feed first said it ended}."""
    rows = [r for r in iter_rows(d, SPORTS_FILE) if r.get("k") == "sp"] + list(extra_sp or [])
    rows.sort(key=lambda r: r.get("rt", 0))
    last: dict = {}
    goals: dict = defaultdict(list)
    ended: dict = {}
    for r in rows:
        g = f"g:{r.get('gameId')}"
        t = r.get("rt", 0) / 1000.0
        if r.get("ended") is True:
            ended.setdefault(g, t)
        sc = parse_score(r.get("score"))
        if sc is None:
            continue
        p = last.get(g)
        last[g] = sc
        if p is None:
            continue
        dh, da = sc[0] - p[0], sc[1] - p[1]
        if (dh, da) == (1, 0):
            goals[g].append((t, r.get("homeTeam")))
        elif (dh, da) == (0, 1):
            goals[g].append((t, r.get("awayTeam")))
    return goals, ended


def fast_index(line: str) -> int | None:
    """The token index of a market row without parsing it: rows are written as
    {"i":N,...} (book, pc, trade, tick)."""
    if not line.startswith('{"i":'):
        return None
    k = line.find(",", 5)
    try:
        return int(line[5:k])
    except ValueError:
        return None


def iter_lines(d: str):
    for name in sorted(os.listdir(d)):
        if not MARKET_FILE.match(name):
            continue
        with gzip.open(os.path.join(d, name), "rt") as f:
            try:
                for line in f:
                    yield line
            except (EOFError, zlib.error, OSError):
                continue


class Watch:
    """One moneyline Yes token: its book and its trailing best bids."""
    __slots__ = ("book", "trail", "cool_until", "meta", "pending")

    def __init__(self, meta: dict):
        self.book = Book()
        self.trail: deque = deque()          # (t, bb) at moments with a sound book
        self.cool_until = 0.0
        self.meta = meta
        self.pending: list = []              # exits that found no bid: (trade index, label, deadline)


def run_day(d: str) -> tuple[list[dict], dict]:
    meta = read_meta(d)
    ml = {i: m for i, m in meta.items() if m.get("fam") == "moneyline" and m.get("side") == 0}
    extra_sp, dropped = pre_scan(d)
    goals, ended = goals_by_game(d, extra_sp)
    outcomes = read_outcomes(d)
    watch = {i: Watch(m) for i, m in ml.items()}
    ko = {i: _ko(m.get("ko")) for i, m in ml.items()}
    trades: list[dict] = []
    heap: list = []                           # (time, trade index, label)
    counts = defaultdict(int)

    def snap(i):
        b = watch[i].book
        size = b.asks.get(b.ba, 0.0) if b.ba else 0.0
        return b.bb, b.ba, size

    for line in iter_lines(d):
        i = fast_index(line)
        if i is None or i not in watch:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        k = r.get("k")
        if k not in ("book", "pc") or not r.get("ts"):
            continue
        t = r["ts"] / 1000.0
        while heap and heap[0][0] <= t:
            _, ti, label = heapq.heappop(heap)
            settle_check(trades[ti], label, snap(trades[ti]["i"]), heap, ti, watch[trades[ti]["i"]], t)
        w = watch[i]
        w.book.apply(r)
        bb, ba = w.book.bb, w.book.ba
        if w.pending:                          # an exit waiting for the first bid
            keep = []
            for ti, label, deadline in w.pending:
                if bb > 0 and t <= deadline:
                    trades[ti][label], trades[ti][label + "_bid"] = ret(trades[ti]["ask_in"], bb), bb
                elif t > deadline:
                    trades[ti][label], trades[ti][label + "_bid"] = ret(trades[ti]["ask_in"], 0.0), 0.0
                else:
                    keep.append((ti, label, deadline))
            w.pending = keep
        sound = bb > 0 and 0 < ba < 1 and ba > bb and ba - bb <= MAX_SPREAD + 1e-9
        while w.trail and w.trail[0][0] < t - WINDOW_S:
            w.trail.popleft()
        if bb > 0 and w.trail and t >= w.cool_until:
            low = min(x for _, x in w.trail)
            g = w.meta.get("game")
            k0 = ko.get(i)
            in_play = k0 is not None and t >= k0 and not (g in ended and t >= ended[g])
            if bb - low >= JUMP - 1e-9 and in_play:
                counts["triggers"] += 1
                w.cool_until = t + COOLDOWN_S
                trades.append({"i": i, "game": g, "item": w.meta.get("item"), "title": w.meta.get("title"),
                               "cid": w.meta.get("cid"), "t": t, "bb_low": low, "bb_jump": bb})
                heapq.heappush(heap, (t + ENTRY_S, len(trades) - 1, "entry"))
        if sound:
            w.trail.append((t, bb))
    while heap:                                # what is left: the book as the tape ended
        _, ti, label = heapq.heappop(heap)
        settle_check(trades[ti], label, snap(trades[ti]["i"]), heap, ti, watch[trades[ti]["i"]], None,
                     final=True)
    for w in watch.values():                   # exits still waiting for a bid when the tape ended
        for ti, label, _ in w.pending:
            trades[ti]["cut"] = True

    out = []
    for tr in trades:
        if "ask_in" not in tr:
            counts[tr.get("skip", "no entry")] += 1
            continue
        g = tr["game"]
        if any(tr["t"] <= x <= tr["t"] + ENTRY_S + max(EXIT_S, *SECONDARY_EXITS.values()) + NO_BID_WAIT_S
               for x in dropped.get(g, [])):
            counts["the recorder dropped the game before the exit"] += 1
            continue
        if tr.get("cut"):
            counts["the day's tape ended before an exit"] += 1
            for lab in ("x30", "x120", "x300"):
                tr.setdefault(lab, None)
        later = [(gt, who) for gt, who in goals.get(g, []) if tr["t"] <= gt <= tr["t"] + GOAL_AFTER_S]
        tr["goal_after"] = bool(later)
        tr["goal_for"] = (None if not later else
                          "draw" if str(tr["item"] or "").startswith("Draw") else
                          (later[0][1] == tr["item"]))
        res = outcomes.get(tr["cid"])
        tr["held"] = None if res is None else ret(tr["ask_in"], float(res), sell_fee=False)
        out.append(tr)
    return out, dict(counts)


def ret(p_in: float, p_out: float, sell_fee: bool = True) -> float:
    """Net per $1 staked, both taker fees (none on a result that pays itself)."""
    return (p_out - (fee(p_out) if sell_fee else 0.0) - p_in - fee(p_in)) / p_in


def settle_check(tr: dict, label: str, state: tuple, heap: list, ti: int, w, now, final: bool = False) -> None:
    """A checkpoint of one trade: its entry, or one of its exits."""
    bb, ba, size = state
    if label == "entry":
        if final:
            tr["skip"] = "the tape ended before the entry"
            return
        if not (bb > 0 and 0 < ba < 1 and ba > bb and ba - bb <= MAX_SPREAD + 1e-9):
            tr["skip"] = "spread or no book at entry"
            return
        if ba > MAX_ASK + 1e-9:
            tr["skip"] = "ask above the cap at entry"
            return
        tr["ask_in"], tr["ask_usd"] = ba, round(ba * size, 2)
        tr["fills_50"] = ba * size >= FILL_USD
        if not final:
            heapq.heappush(heap, (tr["t"] + ENTRY_S + EXIT_S, ti, "x120"))
            for lab, off in SECONDARY_EXITS.items():
                heapq.heappush(heap, (tr["t"] + ENTRY_S + off, ti, lab))
        return
    if "ask_in" not in tr:
        return
    if final:                                     # the day's tape ended first: no exit is known
        tr["cut"] = True
        return
    if bb > 0:
        tr[label] = ret(tr["ask_in"], bb)
        tr[label + "_bid"] = bb
    else:                                         # no bid: the first one within NO_BID_WAIT_S, else 0
        w.pending.append((ti, label, now + NO_BID_WAIT_S))


# ── the verdict ──────────────────────────────────────────────────────────────

def boot_mean(rows: list[dict], key: str, draws: int = 2000, seed: int = 11) -> tuple:
    by = defaultdict(list)
    for r in rows:
        if r.get(key) is not None:
            by[r["game"]].append(r[key])
    games = list(by)
    if not games:
        return None, None, None
    rng = random.Random(seed)
    means = []
    for _ in range(draws):
        vals = [v for g in (rng.choice(games) for _ in games) for v in by[g]]
        means.append(sum(vals) / len(vals))
    means.sort()
    allv = [v for vs in by.values() for v in vs]
    return sum(allv) / len(allv), means[int(0.025 * draws)], means[int(0.975 * draws) - 1]


def verdict_days(by_day: dict, complete: set) -> tuple[list[str], str]:
    """The test days the verdict reads, under the stopping rule, and the verdict."""
    used, n, games = [], 0, set()
    for day in sorted(by_day):
        if day in DISCOVERY or day not in complete:
            continue
        used.append(day)
        rows = [r for r in by_day[day] if r.get("x120") is not None]
        n += len(rows)
        games |= {r["game"] for r in rows}
        if n >= MIN_TRADES and len(games) >= MIN_GAMES:
            rows = [r for d in used for r in by_day[d] if r.get("x120") is not None]
            m, lo, hi = boot_mean(rows, "x120")
            tag = "PASS" if lo > 0 else "FAIL" if hi < 0 else "INCONCLUSIVE"
            return used, (f"{tag}: mean net {m:+.2%} [{lo:+.2%}, {hi:+.2%}] on {len(rows)} trades "
                          f"in {len(games)} games ({used[0]} to {used[-1]})")
    return used, f"NOT ENOUGH DATA YET ({n} trades in {len(games)} games on complete test days; " \
                 f"need {MIN_TRADES} in {MIN_GAMES})"


def describe(rows: list[dict], name: str) -> list[str]:
    out = [f"{name}: {len(rows)} trades in {len({r['game'] for r in rows})} games"]
    for key, lab in (("x30", "+30 s"), ("x120", "+2 min (the rule)"), ("x300", "+5 min"), ("held", "held to the result")):
        m, lo, hi = boot_mean(rows, key)
        if m is not None:
            n = sum(r.get(key) is not None for r in rows)
            out.append(f"  exit {lab:19s} mean {m:+.2%} [{lo:+.2%}, {hi:+.2%}]  n {n}")
    for flag, lab in ((True, "a goal message came within 3 min"), (False, "no goal message within 3 min")):
        sub = [r for r in rows if r.get("goal_after") is flag]
        m, lo, hi = boot_mean(sub, "x120")
        if m is not None:
            out.append(f"  {lab:34s} {len(sub):4d} trades, +2 min {m:+.2%} [{lo:+.2%}, {hi:+.2%}]")
    sub = [r for r in rows if r.get("goal_for") is True]
    m, lo, hi = boot_mean(sub, "x120")
    if m is not None:
        out.append(f"  ... and the goal was for that side   {len(sub):4d} trades, +2 min {m:+.2%} [{lo:+.2%}, {hi:+.2%}]")
    if rows:
        out.append(f"  a $50 order would have filled at the ask: {sum(bool(r.get('fills_50')) for r in rows)}/{len(rows)}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--days", nargs="*")
    ap.add_argument("--out")
    a = ap.parse_args()
    if not os.path.isdir(a.root):
        raise SystemExit(f"no race tape at {a.root}")
    days = a.days or sorted(x for x in os.listdir(a.root) if re.match(r"\d{4}-\d{2}-\d{2}$", x))
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    complete = {d for d in days if d < today}
    by_day, all_counts = {}, defaultdict(int)
    for day in days:
        rows, counts = run_day(os.path.join(a.root, day))
        by_day[day] = rows
        for k, v in counts.items():
            all_counts[k] += v
        print(f"{day}: {counts.get('triggers', 0)} triggers, {len(rows)} trades"
              f"{'' if day in complete else ' (still recording)'}", flush=True)
    print(f"skipped: { {k: v for k, v in all_counts.items() if k != 'triggers'} }")
    disc = [r for d in days if d in DISCOVERY for r in by_day[d]]
    if disc:
        print("\n".join(describe(disc, "DISCOVERY (11-27, not the test)")))
    used, text = verdict_days(by_day, complete)
    print("VERDICT  " + text)
    if used and not text.startswith("NOT ENOUGH"):
        print("\n".join(describe([r for d in used for r in by_day[d]], "TEST (the verdict's days)")))
        later = [r for d in sorted(by_day) if d in complete and d not in DISCOVERY and d > used[-1] for r in by_day[d]]
        if later:
            print("\n".join(describe(later, "LATER DAYS (a further look, not the verdict)")))
    if a.out:
        with open(a.out, "w") as f:
            json.dump({d: rs for d, rs in by_day.items() if d in DISCOVERY or d in complete}, f)


if __name__ == "__main__":
    main()
