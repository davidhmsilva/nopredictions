#!/usr/bin/env python3
"""
H-GOAL-RACE: does Polymarket's sports websocket reach us before its order book
has repriced a goal, by more than the second every soccer market holds a
marketable order? Pre-registered 2026-11-27, before any race tape existed.

DATA     data/race_tape/<day>/ from goal_race_recorder.py.

GOAL     A sports message (k=sp) for a game in the day's meta whose score "h-a" is
         one goal more for exactly one side than the game's previous message,
         and that previous message came at most PREV_MAX_S earlier. t0 is its
         receive time. A goal is reverted (VAR, a feed correction) if a message
         of the same game within REVERT_S shows the old score again. Reverted
         goals are counted and left out of the primary.

BOOK     The scorer's moneyline Yes token: the moneyline market whose item is the
         scoring team's name, as the message names it (homeTeam / awayTeam).
         Gamma's team ordering stored it in the meta. A name that matches no
         moneyline market of the game skips the goal. Best bid and ask are the
         exchange's own, from every book row and every price change.

PRIMARY  The book was two-sided at t0 - 60 s with a spread of at most 5pp, and
         the mid moved at least MIN_MOVE between t0 - 60 s and t0 + 120 s.
         (Amended 2026-11-27, before any tape was read. A reference only 15 s
         before t0 would hide the goals for which the feed is late: their book
         would already have moved, the move would look small, and they would
         leave the sample. Goals whose book moved between t0 - 180 s and
         t0 - 60 s are counted apart, as "moved before t0 - 60 s".)

MEASURE  lead_s = t_half - t0. t_half is the first moment in
         [t0 - 60 s, t0 + 60 s] at which the mid has covered half its move, on
         the exchange's clock: the `ts` of the price change that got it there,
         moved onto ours by the day's median (rt - ts) of price changes. When
         our event loop is busy, the market rows' own receive times run late; the
         exchange's timestamps do not. t0 needs no such care, because the sports
         feed runs in a process of its own. lead_rt is the same on our receive
         times, reported beside it. Positive means the score message came first.
         (Amended 2026-11-27, before any race tape was read: the first version
         used receive times for the book. The server's first minutes showed
         event-loop stalls of up to 110 ms.)

VERDICT  Median lead_s over the primary goals, with a 95% CI by bootstrap over
         games:
         - PASS          median > ARRIVE_S (0.3 s to send an order + the 1 s
                         hold) and the CI's lower bound > 0
         - FAIL          median <= 0: the book is there first
         - INCONCLUSIVE  anything else
         Under 100 primary goals in 50 games: not enough data yet.

SECONDARY (described, not part of the verdict)
  - Old asks. Asks on the scorer's Yes at a price <= mid_post - 3pp, still in
    the book at t0 + ARRIVE_S. Reported in $ and as edge
    $ = sum((mid_post - p - fee(p)) * size).
  - Taker buys at those prices after t0 + ARRIVE_S, i.e. what someone took that
    we could have.
  - Decided markets. These are the Over line the new total just crossed, both
    teams to score once both have scored, and the first-half Over in the first
    half. Measured: asks at <= 0.97 at t0 + ARRIVE_S, and when the last of them
    went.
  - Feed lag: rt - ts on trade rows, and the event loop's worst lag a minute.
  - lead_s by league and by half.

    python goal_race_report.py                       # every day in data/race_tape
    python goal_race_report.py --root DIR --days 2026-11-28 2026-11-29
"""
from __future__ import annotations

import argparse
import gzip
import heapq
import json
import os
import random
import re
import statistics
import zlib
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "data", "race_tape")

PREV_MAX_S = 180
REVERT_S = 300
MIN_MOVE = 0.05
MAX_SPREAD = 0.05
ARRIVE_S = 1.3
EDGE = 0.03
DECIDED_MAX = 0.97
FEE_RATE = 0.05
WIN_PRE, WIN_POST = 60.0, 130.0
CHECKS = {"early": -180.0, "pre": -60.0, "t0": 0.0, "arrive": ARRIVE_S, "p5": 5.0, "p30": 30.0,
          "post": 120.0}
MIN_GOALS, MIN_GAMES = 100, 50
SCORE = re.compile(r"^\s*(\d+)\s*-\s*(\d+)\s*$")


def fee(p: float) -> float:
    return FEE_RATE * p * (1 - p)


# ── reading ──────────────────────────────────────────────────────────────────

def read_meta(d: str) -> dict:
    out = {}
    p = os.path.join(d, "meta.jsonl.gz")
    if not os.path.exists(p):
        return out
    with gzip.open(p, "rt") as f:
        try:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    out[r["i"]] = r
        except (EOFError, zlib.error):
            pass
    return out


MARKET_FILE = re.compile(r"^\d{2}\.jsonl\.gz$")
SPORTS_FILE = re.compile(r"^sp-\d{2}\.jsonl\.gz$")


def iter_rows(d: str, pattern=MARKET_FILE):
    """Every row of a day's market files (or, with SPORTS_FILE, its sports files)
    in receive order. A file still being written can end in a cut gzip member:
    what came before it is kept."""
    for name in sorted(os.listdir(d)):
        if not pattern.match(name):
            continue
        with gzip.open(os.path.join(d, name), "rt") as f:
            try:
                for line in f:
                    if line.strip():
                        try:
                            yield json.loads(line)
                        except ValueError:
                            continue
            except (EOFError, zlib.error, OSError):
                continue


# ── goals ────────────────────────────────────────────────────────────────────

def parse_score(s) -> tuple[int, int] | None:
    m = SCORE.match(str(s or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def find_goals(sp_rows: list[dict], games: set) -> tuple[list[dict], Counter]:
    """Goals from the sports messages of the games the tape followed."""
    prev: dict[str, tuple] = {}
    goals: list[dict] = []
    skipped = Counter()
    history: dict[str, list] = defaultdict(list)
    for r in sp_rows:
        g = f"g:{r.get('gameId')}"
        if g not in games:
            continue
        sc = parse_score(r.get("score"))
        if sc is None:
            continue
        rt = r["rt"] / 1000.0
        history[g].append((rt, sc))
        p = prev.get(g)
        prev[g] = (rt, sc)
        if p is None or sc == p[1]:
            continue
        dh, da = sc[0] - p[1][0], sc[1] - p[1][1]
        if dh < 0 or da < 0:
            skipped["score went down (a correction)"] += 1
            continue
        if (dh, da) not in ((1, 0), (0, 1)):
            skipped["score jump not one goal"] += 1
            continue
        if rt - p[0] > PREV_MAX_S:
            skipped["previous message too old"] += 1
            continue
        side = "home" if dh == 1 else "away"
        goals.append({"game": g, "t0": rt, "side": side, "old": p[1], "new": sc,
                      "team": r.get("homeTeam") if side == "home" else r.get("awayTeam"),
                      "league": r.get("leagueAbbreviation"), "period": r.get("period"),
                      "elapsed": r.get("elapsed")})
    for x in goals:
        x["reverted"] = any(x["t0"] < rt <= x["t0"] + REVERT_S and sc == x["old"]
                            for rt, sc in history[x["game"]])
    return goals, skipped


def tokens_for(goal: dict, by_game: dict) -> dict:
    """The tokens a goal is measured on: {"ml": i} for the scorer's moneyline Yes,
    and the decided markets' Yes/Over tokens as {"over": i, "btts": i, "h1": i}."""
    out = {}
    ms = by_game.get(goal["game"], [])
    team = goal.get("team")
    for m in ms:
        if m.get("side") != 0:
            continue
        if m.get("fam") == "moneyline" and team and m.get("item") == team:
            out["ml"] = m["i"]
    old_t, new_t = sum(goal["old"]), sum(goal["new"])
    for m in ms:
        if m.get("side") != 0:
            continue
        line = m.get("line")
        try:
            line = float(line) if line is not None else None
        except (TypeError, ValueError):
            line = None
        outs = [str(o).lower() for o in m.get("outs") or []]
        if m.get("fam") == "totals" and line is not None and old_t < line < new_t and outs[:1] == ["over"]:
            out["over"] = m["i"]
        if (m.get("fam") == "first_half_totals" and line is not None and old_t < line < new_t
                and outs[:1] == ["over"] and str(goal.get("period") or "").upper() == "1H"):
            out["h1"] = m["i"]
        if (m.get("fam") == "both_teams_to_score" and min(goal["new"]) == 1 and min(goal["old"]) == 0
                and outs[:1] == ["yes"]):
            out["btts"] = m["i"]
    return out


# ── books ────────────────────────────────────────────────────────────────────

class Book:
    __slots__ = ("bb", "ba", "asks")

    def __init__(self):
        self.bb, self.ba, self.asks = 0.0, 0.0, {}

    def apply(self, r: dict) -> None:
        k = r["k"]
        if k == "book":
            b, a = r.get("b") or [], r.get("a") or []
            self.asks = {float(p): float(s) for p, s in a}
            self.bb = float(b[0][0]) if b else 0.0
            self.ba = float(a[0][0]) if a else 0.0
        elif k == "pc":
            if r.get("side") == "SELL":
                if r["s"] > 0:
                    self.asks[r["p"]] = r["s"]
                else:
                    self.asks.pop(r["p"], None)
            # the exchange's best bid and ask after the change. 0 is no bid; an ask of 0
            # or of 1 and above is no ask. A best that vanished must not stay in the book.
            if "bb" in r:
                self.bb = r["bb"] if r["bb"] > 0 else 0.0
            if "ba" in r:
                self.ba = r["ba"] if 0 < r["ba"] < 1 else 0.0

    def mid(self) -> float | None:
        if self.bb > 0 and 0 < self.ba < 1 and self.ba > self.bb:
            return (self.bb + self.ba) / 2
        return None

    def snap(self) -> dict:
        lv = sorted((p, s) for p, s in self.asks.items() if s > 0 and (self.ba == 0 or p >= self.ba - 1e-9))
        return {"bb": self.bb, "ba": self.ba, "mid": self.mid(), "asks": lv[:30]}


def measure_day(d: str) -> tuple[list[dict], dict]:
    """Every goal of one day, measured. Book times are the exchange's (`ts`) moved
    onto our clock by the day's median rt - ts of price changes, so a row we read
    late still counts at the moment it happened. Rows without `ts` keep `rt`."""
    meta = read_meta(d)
    by_game: dict[str, list] = defaultdict(list)
    for m in meta.values():
        by_game[m.get("game")].append(m)
    sp, lag, feed, offs = [], [], [], []
    for r in iter_rows(d):
        k = r.get("k")
        if k == "pc":
            if r.get("ts") and len(offs) < 500_000:
                offs.append(r["rt"] - r["ts"])
        elif k == "sp":                               # the first hours of 11-27 kept them here
            sp.append(r)
        elif k == "note" and "lag_ms" in r:
            lag.append(r["lag_ms"])
    off_ms = statistics.median(offs) if offs else 0.0
    sp += [r for r in iter_rows(d, SPORTS_FILE) if r.get("k") == "sp"]
    sp.sort(key=lambda r: r.get("rt", 0))
    goals, skipped = find_goals(sp, set(by_game))
    watch: dict[int, list] = defaultdict(list)       # token -> [(goal index, key)]
    heap: list = []
    for gi, g in enumerate(goals):
        g["tok"] = tokens_for(g, by_game)
        if "ml" not in g["tok"]:
            skipped["no scorer market"] += 1
        for key, i in g["tok"].items():
            watch[i].append((gi, key))
            for label, off in CHECKS.items():
                heapq.heappush(heap, (g["t0"] + off, gi, key, label, i))
        g["snaps"] = {}
        g["series"] = defaultdict(list)
        g["trades"] = defaultdict(list)
    books: dict[int, Book] = defaultdict(Book)
    for r in iter_rows(d):
        rt = r.get("rt", 0) / 1000.0
        tx = (r["ts"] + off_ms) / 1000.0 if r.get("ts") else rt      # when it happened, on our clock
        while heap and heap[0][0] <= tx:
            _, gi, key, label, i = heapq.heappop(heap)
            goals[gi]["snaps"].setdefault(key, {})[label] = books[i].snap()
        i = r.get("i")
        if i is None or i not in watch:
            continue
        k = r.get("k")
        if k == "trade":
            if r.get("ts"):
                feed.append(r["rt"] - r["ts"])
            for gi, key in watch[i]:
                t0 = goals[gi]["t0"]
                if t0 - WIN_PRE <= tx <= t0 + WIN_POST:
                    goals[gi]["trades"][key].append((tx - t0, r.get("p"), r.get("s"), r.get("side")))
            continue
        if k not in ("book", "pc"):
            continue
        books[i].apply(r)
        for gi, key in watch[i]:
            t0 = goals[gi]["t0"]
            if t0 - WIN_PRE <= tx <= t0 + WIN_POST:
                goals[gi]["series"][key].append((tx - t0, books[i].bb, books[i].ba, rt - t0))
    while heap:                                       # checks after the last row: the book as it ended
        _, gi, key, label, i = heapq.heappop(heap)
        goals[gi]["snaps"].setdefault(key, {})[label] = books[i].snap()
    return ([summarise(g) for g in goals],
            {"skipped": skipped, "lag_ms": lag, "feed_ms": feed, "off_ms": [off_ms] if offs else []})


def summarise(g: dict) -> dict:
    out = {k: g[k] for k in ("game", "t0", "side", "old", "new", "team", "league", "period",
                             "elapsed", "reverted")}
    out["old"], out["new"] = list(g["old"]), list(g["new"])
    s = g["snaps"].get("ml", {})
    pre, post = (s.get("pre") or {}), (s.get("post") or {})
    mp, mq = pre.get("mid"), post.get("mid")
    out["ml"] = "ml" in g["tok"]
    out["spread_pre"] = (pre.get("ba", 0) - pre.get("bb", 0)) if mp is not None else None
    out["mid_pre"], out["mid_post"] = mp, mq
    out["move"] = (mq - mp) if (mp is not None and mq is not None) else None
    out["primary"] = bool(out["ml"] and not g["reverted"] and mp is not None and mq is not None
                          and out["spread_pre"] <= MAX_SPREAD + 1e-9 and out["move"] >= MIN_MOVE)
    out["lead_s"] = out["lead_rt"] = None
    if out["move"] is not None and out["move"] > 0:
        half = mp + out["move"] / 2
        for t, bb, ba, t_rt in g["series"].get("ml", []):
            if bb > 0 and 0 < ba < 1 and ba > bb and (bb + ba) / 2 >= half - 1e-9:
                out["lead_s"], out["lead_rt"] = round(t, 3), round(t_rt, 3)
                break
    out["mids"] = {lab: (s.get(lab) or {}).get("mid") for lab in CHECKS}
    me = out["mids"].get("early")
    out["moved_early"] = bool(out["ml"] and not g["reverted"] and me is not None and mp is not None
                              and mp - me >= MIN_MOVE / 2)
    arr = s.get("arrive") or {}
    if mq is not None:
        lv = [(p, z) for p, z in arr.get("asks", []) if p <= mq - EDGE]
        out["stale_usd"] = round(sum(p * z for p, z in lv), 2)
        out["stale_edge_usd"] = round(sum((mq - p - fee(p)) * z for p, z in lv), 2)
        took = [(t, p, z) for t, p, z, side in g["trades"].get("ml", [])
                if t > ARRIVE_S and side == "BUY" and p is not None and p <= mq - EDGE]
        out["taken_after_usd"] = round(sum(p * z for _, p, z in took), 2)
        out["taken_after_first_s"] = round(took[0][0], 3) if took else None
    for key in ("over", "btts", "h1"):
        if key not in g["tok"]:
            continue
        sk = g["snaps"].get(key, {})
        lv = [(p, z) for p, z in (sk.get("arrive") or {}).get("asks", []) if p <= DECIDED_MAX]
        gone = None
        for t, bb, ba, _rt in g["series"].get(key, []):
            if t >= 0 and (ba == 0 or ba > DECIDED_MAX):
                gone = round(t, 3)
                break
        t0asks = [(p, z) for p, z in (sk.get("t0") or {}).get("asks", []) if p <= DECIDED_MAX]
        out[key] = {"usd_t0": round(sum(p * z for p, z in t0asks), 2),
                    "usd_arrive": round(sum(p * z for p, z in lv), 2),
                    "edge_arrive": round(sum((1 - p - fee(p)) * z for p, z in lv), 2),
                    "gone_s": gone}
    return out


# ── the report ───────────────────────────────────────────────────────────────

def boot_median(rows: list[dict], key: str, draws: int = 2000, seed: int = 7) -> tuple:
    by_game = defaultdict(list)
    for r in rows:
        by_game[r["game"]].append(r[key])
    games = list(by_game)
    rng = random.Random(seed)
    meds = []
    for _ in range(draws):
        vals = [v for g in (rng.choice(games) for _ in games) for v in by_game[g]]
        meds.append(statistics.median(vals))
    meds.sort()
    return meds[int(0.025 * draws)], meds[int(0.975 * draws) - 1]


def verdict(primary: list[dict]) -> str:
    rows = [r for r in primary if r["lead_s"] is not None]
    n_games = len({r["game"] for r in rows})
    if len(rows) < MIN_GOALS or n_games < MIN_GAMES:
        return f"NOT ENOUGH DATA YET ({len(rows)} primary goals in {n_games} games; need {MIN_GOALS} in {MIN_GAMES})"
    med = statistics.median(r["lead_s"] for r in rows)
    lo, hi = boot_median(rows, "lead_s")
    if med > ARRIVE_S and lo > 0:
        return f"PASS: median lead {med:+.2f}s [{lo:+.2f}, {hi:+.2f}] > {ARRIVE_S}s"
    if med <= 0:
        return f"FAIL: median lead {med:+.2f}s [{lo:+.2f}, {hi:+.2f}]: the book is there first"
    return f"INCONCLUSIVE: median lead {med:+.2f}s [{lo:+.2f}, {hi:+.2f}]"


def q(vals, p):
    vals = sorted(vals)
    return vals[min(len(vals) - 1, int(p * len(vals)))] if vals else None


def report(rows: list[dict], extra: dict) -> str:
    out = []
    w = out.append
    sk = extra["skipped"]
    w(f"goals {len(rows)}  reverted {sum(r['reverted'] for r in rows)}  skipped {dict(sk)}")
    prim = [r for r in rows if r["primary"]]
    w(f"primary goals {len(prim)} in {len({r['game'] for r in prim})} games; "
      f"with a half-move time {sum(r['lead_s'] is not None for r in prim)}")
    w("VERDICT  " + verdict(prim))
    early = sum(r.get("moved_early", False) for r in rows)
    w(f"goals whose scorer's mid had already risen >= {MIN_MOVE / 2:.1%} between t0-180s and t0-60s "
      f"(a feed later than a minute, or another event): {early}")
    leads = [r["lead_s"] for r in prim if r["lead_s"] is not None]
    if leads:
        w(f"lead_s  p10 {q(leads, .1):+.2f}  p25 {q(leads, .25):+.2f}  median {q(leads, .5):+.2f}  "
          f"p75 {q(leads, .75):+.2f}  p90 {q(leads, .9):+.2f}")
        w(f"  share with lead > {ARRIVE_S}s: {sum(x > ARRIVE_S for x in leads) / len(leads):.0%}   "
          f"> 0: {sum(x > 0 for x in leads) / len(leads):.0%}")
    lrt = [r["lead_rt"] for r in prim if r.get("lead_rt") is not None]
    if lrt:
        w(f"lead_rt (our receive times for the book too): median {q(lrt, .5):+.2f}  "
          f"p25 {q(lrt, .25):+.2f}  p75 {q(lrt, .75):+.2f}")
    st = [r for r in prim if r.get("stale_usd") is not None]
    if st:
        w(f"old asks on the scorer at t0+{ARRIVE_S}s (<= mid_post - {EDGE:.0%}): "
          f"goals with >= $50: {sum(r['stale_usd'] >= 50 for r in st)}/{len(st)}; "
          f"$ total {sum(r['stale_usd'] for r in st):,.0f}; edge $ {sum(r['stale_edge_usd'] for r in st):,.0f}")
        w(f"  taken by takers after t0+{ARRIVE_S}s: $ {sum(r['taken_after_usd'] for r in st):,.0f} "
          f"in {sum(r['taken_after_usd'] > 0 for r in st)} goals")
    for key, name in (("over", "Over line just crossed"), ("btts", "both teams to score"),
                      ("h1", "first-half Over")):
        xs = [r[key] for r in rows if key in r and not r["reverted"]]
        if not xs:
            continue
        gone = [x["gone_s"] for x in xs if x["gone_s"] is not None]
        w(f"decided: {name}: {len(xs)} goals; asks <= {DECIDED_MAX} at t0 ${sum(x['usd_t0'] for x in xs):,.0f}, "
          f"at t0+{ARRIVE_S}s ${sum(x['usd_arrive'] for x in xs):,.0f} (edge ${sum(x['edge_arrive'] for x in xs):,.0f}); "
          f"last cheap ask gone, median {q(gone, .5) if gone else '-'}s")
    by_lg = defaultdict(list)
    for r in prim:
        if r["lead_s"] is not None:
            by_lg[r["league"]].append(r["lead_s"])
    if by_lg:
        w("lead_s by league (>= 5 goals): " + ", ".join(
            f"{lg} {statistics.median(v):+.1f}s/{len(v)}" for lg, v in
            sorted(by_lg.items(), key=lambda kv: -len(kv[1])) if len(v) >= 5))
    if extra.get("feed_ms"):
        f = extra["feed_ms"]
        w(f"market feed rt - ts (ms): p10 {q(f, .1)}  median {q(f, .5)}  p90 {q(f, .9)}  n {len(f)}")
    if extra.get("off_ms"):
        w(f"price-change rt - ts, the day's median (ms): {', '.join(f'{x:.0f}' for x in extra['off_ms'])}")
    if extra.get("lag_ms"):
        lg = extra["lag_ms"]
        w(f"event loop worst lag a minute (ms): median {q(lg, .5)}  p90 {q(lg, .9)}  max {max(lg)}")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--days", nargs="*")
    ap.add_argument("--out", default=None, help="write the goal rows here as JSON")
    a = ap.parse_args()
    if not os.path.isdir(a.root):
        raise SystemExit(f"no race tape at {a.root}")
    days = a.days or sorted(x for x in os.listdir(a.root) if re.match(r"\d{4}-\d{2}-\d{2}$", x))
    rows, extra = [], {"skipped": Counter(), "lag_ms": [], "feed_ms": [], "off_ms": []}
    for day in days:
        r, e = measure_day(os.path.join(a.root, day))
        rows += r
        extra["skipped"].update(e["skipped"])
        extra["lag_ms"] += e["lag_ms"]
        extra["feed_ms"] += e["feed_ms"]
        extra["off_ms"] += e["off_ms"]
        print(f"{day}: {len(r)} goals", flush=True)
    print(report(rows, extra))
    if a.out:
        with open(a.out, "w") as f:
            json.dump(rows, f)


if __name__ == "__main__":
    main()
