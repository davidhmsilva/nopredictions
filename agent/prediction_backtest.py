#!/usr/bin/env python3
"""
H-EXACT-SCORE: the test behind the Prediction Agent (2026-12-09). Research only,
places nothing.

THE IDEA
--------
On 2026-12-08 Grok answered "who wins and who scores?" with Barcelona 2-1 City
and the three scorers, and was right; 4.8M people saw it. That question is what
Polymarket's exact-score books sell: ~33 cells a game, bought by people who
want the story, not the price. The same game's 1X2 and Over/Under 2.5 are the
liquid, sharp lines (PM's mid IS the Pinnacle line, finding_pm_mid_is_pinnacle).
A score distribution fitted to those lines prices every exact score. Where an
exact-score book drifts from it by more than the toll (half-spread + 5% sports
fee), a taker who buys the cheap cells makes money.

The Price Reader already measured exact scores by price ALONE: buying "No" at
0.88-0.97 lost -1.66% on 1,599 positions (the toll). This asks whether a price
taken from the main lines picks the cells better than the price level does.

DATA
----
agent/data/soccer_live on the server (soccer_live_recorder.py): the real CLOB
book of every Polymarket soccer market of every game, every minute from 10
minutes before kick-off, since 2026-09-13, and how each market resolved.
`extract` runs there, streaming one day at a time, and writes one line a game.

PRE-REGISTRATION (written 2026-12-09, before any outcome in this test was read)
------------------------------------------------------------------------------
Universe: every game with an exact-score event and kick-off in
[2026-09-13, 2026-12-08]. Entry snapshot = the first recorded minute 2 to 10.5
minutes before kick-off (the live agent trades in that same window). Close =
the last recorded minute in the 2 minutes before kick-off.

Inputs, per game, at the entry snapshot: the three 1X2 "Yes" mids, each from a
two-sided book with spread <= 0.04, summing to 0.97-1.08, normalised to 1; the
O/U 2.5 Over mid, two-sided, spread <= 0.04. A game missing any is skipped.
Teams A and B are the title's order ("A vs. B"); an exact-score question must
read exactly "Exact Score: A x - y B?" with A and B the moneyline's own names
(never a substring match), or the cell is skipped.

Model M0 (primary): Dixon-Coles over 0-10 goals a side, (lambda_A, lambda_B,
rho) fitted by least squares to the four inputs, lambda in [0.05, 6], rho in
[-0.25, 0.25]; a fit that misses its inputs by more than 2pp RMS skips the game
(H-TAIL-CONSISTENCY's model, which priced the soccer tail within ~0.7pp).
Nothing is fitted on outcomes, teams or leagues. A cell's fair q = M[x, y];
"Any Other Score" = 1 - the model's mass on the listed cells.

Prices: "Yes" at the CLOB ask; "No" at 1 - the Yes bid. Book gate: two-sided,
spread <= 0.03, $25+ in the top three levels of the side taken. Cost a share
c = a + 0.05 * a * (1 - a) (Polymarket's sports taker fee). Expected return a
unit staked r = q / c - 1. A bet stakes 1 unit; it wins 1/c - 1 or loses 1.

Arms (thresholds fixed here, not chosen on the data):
  YES10  (primary)  "Yes" where 0.02 <= ask <= 0.50 and r >= +10%; at most
                    the 2 best r a game.
  NO2    (primary)  "No" where 0.50 <= No ask <= 0.98 and r >= +2%; at most
                    the 2 best r a game.
  HEAD   (control)  the Grok way: "Yes" on the model's most likely listed
                    score, every game, gate only. Expected to pay the toll.
Secondary, intervals and no claim: YES at r >= 5/20/30%, NO at 1/4%, no cap a
game; by cell kind (draw, A wins, B wins, any other) and price band; model M1
(adds O/U 1.5 and 3.5 and BTTS when two-sided); calibration where model and
price disagree; Polymarket CLV (close mid / entry ask - 1).

Split: discovery = kick-off before 2026-11-01; TEST = 2026-11-01 to 12-08. The
verdict reads only the test half: yield with a 90% bootstrap interval over
games (2,000 resamples).
  * interval wholly above 0, and discovery above 0: the arm books paper trades.
  * point above 0, interval across 0: not enough data yet; the arm books
    paper trades with a small daily cap and the weekly review decides.
  * point below 0: the arm runs in shadow (measured, never booked).

H-ALL-MARKETS (written 2026-12-09, after H-EXACT-SCORE's verdict, before any
outcome of this test was read). The operator's correction: a prediction is not
a bet on one cell. Grok read the teams (form, absences, the ground); and once a
game is predicted, any of its markets can be bet, whichever pays best against
the predicted probability.

Three predictors of the score distribution, same games, same entry snapshot:
  MARKET  M0 above (the game's own 1X2 and O/U 2.5).
  FORM    prediction_form.py: Dixon-Coles on the league's results in
          `matches`, half-life 90 days, fitted on results before the Monday
          of the kick-off week (the live agent refits daily); both teams with 8+ league games in the year; the game matched
          to its result row by fixture_match (never a substring).
  BLEND   goals expected = geometric mean of MARKET's and FORM's, 50/50;
          rho from MARKET.
Markets: both outcomes of every market the distribution prices: the result
(three Yes/No), totals and team totals and handicaps at half lines, both teams
to score, exact score. Price 0.02-0.95, the same book gate and fee.
Arm BEST(t): per game, the single outcome with the highest r, if r >= t;
t = 3% (primary), 5%, 10%. Read on the games FORM can predict, for all three
predictors, and MARKET also on every game. Same split, same verdict rules.
Secondary, no claim: BEST by market kind; each predictor's log loss on the
result, goals and BTTS markets against the market's own mid.

    python prediction_backtest.py extract --data DIR --out FILE   # on the server
    python prediction_backtest.py report  --games FILE            # H-EXACT-SCORE
    python prediction_backtest.py allmarkets --games FILE         # H-ALL-MARKETS (needs DATABASE_URL)
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timezone
from typing import Optional

AGENT = os.path.dirname(os.path.abspath(__file__))

FAMS = {"moneyline", "totals", "both_teams_to_score", "soccer_exact_score",
        "soccer_team_totals", "spreads"}
ENTRY_LO_MIN, ENTRY_HI_MIN = 2.0, 10.5
CLOSE_HI_MIN = 2.0
WINDOW_FROM = "2026-09-13"
WINDOW_TO = "2026-12-08"
TEST_FROM = datetime(2026, 11, 1, tzinfo=timezone.utc)


def _ts(s) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00").replace(" ", "T"))
    except (TypeError, ValueError):
        return None


# ── extract (on the server, stdlib only) ─────────────────────────────────────

def _days(data: str) -> list[str]:
    out = []
    for name in sorted(os.listdir(data)):
        if name.endswith(".meta.jsonl.gz"):
            day = name[:10]
            if WINDOW_FROM <= day <= WINDOW_TO:
                out.append(day)
    return out


def _meta(data: str, day: str) -> dict:
    out = {}
    with gzip.open(os.path.join(data, f"{day}.meta.jsonl.gz"), "rt") as fh:
        for line in fh:
            if line.strip():
                m = json.loads(line)
                if m.get("family") in FAMS and "i" in m:
                    out[m["i"]] = m
    return out


def extract(data: str, out: str) -> None:
    """One line a game: its markets' books at the entry and close snapshots,
    and how each market resolved. Books are [bid, bid_size, ask, ask_size,
    bid_usd_top3, ask_usd_top3, last, closed] of token 0."""
    games: dict = {}
    for day in _days(data):
        meta = _meta(data, day)
        ko_of = {i: _ts(m.get("kickoff")) for i, m in meta.items()}
        kos = sorted({k.timestamp() for k in ko_of.values() if k is not None})
        path = os.path.join(data, f"{day}.jsonl.gz")
        if not os.path.exists(path):
            continue
        n = 0
        with gzip.open(path, "rt") as fh:
            for line in fh:
                if not line.strip():
                    continue
                # most minutes are in play: skip them before parsing the JSON
                at = line.find('"ts": "')
                head = _ts(line[at + 7:line.find('"', at + 7)]) if at >= 0 else None
                if head is not None:
                    t = head.timestamp()
                    k = bisect_right(kos, t)
                    if k >= len(kos) or kos[k] - t > ENTRY_HI_MIN * 60:
                        continue
                try:
                    s = json.loads(line)
                except ValueError:
                    continue
                ts = _ts(s.get("ts"))
                if ts is None:
                    continue
                n += 1
                for r in s.get("q") or []:
                    i = r[0]
                    m = meta.get(i)
                    if m is None or ko_of.get(i) is None:
                        continue
                    mtk = (ko_of[i] - ts).total_seconds() / 60.0
                    if mtk <= 0 or mtk > ENTRY_HI_MIN:
                        continue
                    key = f"{m['group']}|{m['kickoff']}"
                    g = games.get(key)
                    if g is None:
                        g = games[key] = {"group": m["group"], "kickoff": m["kickoff"],
                                          "markets": {}, "entry_ts": None, "close_ts": None}
                    cid = m["cid"]
                    mk = g["markets"].get(cid)
                    if mk is None:
                        mk = g["markets"][cid] = {
                            "cid": cid, "family": m.get("family"), "line": m.get("line"),
                            "item": m.get("item"), "question": m.get("question"),
                            "outcomes": m.get("outcomes"), "slug": m.get("event_slug"),
                            "tok0": m.get("token0"), "tok1": m.get("token1"),
                            "entry": None, "close": None}
                    tss = ts.isoformat()
                    if ENTRY_LO_MIN <= mtk <= ENTRY_HI_MIN:
                        if g["entry_ts"] is None or tss == g["entry_ts"]:
                            g["entry_ts"] = tss
                            mk["entry"] = r[1:]
                    if mtk <= CLOSE_HI_MIN:
                        if g["close_ts"] is None or tss >= g["close_ts"]:
                            if g["close_ts"] != tss:
                                for other in g["markets"].values():
                                    other["close"] = None
                            g["close_ts"] = tss
                            mk["close"] = r[1:]
        print(f"{day}: {n} minutes, {len(games)} games so far", flush=True)
    outcomes = {}
    opath = os.path.join(data, "outcomes.jsonl")
    if os.path.exists(opath):
        with open(opath) as fh:
            for line in fh:
                if line.strip():
                    try:
                        o = json.loads(line)
                    except ValueError:
                        continue
                    outcomes[o["cid"]] = o.get("winner")
    kept = 0
    with gzip.open(out, "wt") as fo:
        for g in games.values():
            fams = {mk["family"] for mk in g["markets"].values()}
            if "soccer_exact_score" not in fams or "moneyline" not in fams:
                continue
            for mk in g["markets"].values():
                mk["winner"] = outcomes.get(mk["cid"])
            g["markets"] = list(g["markets"].values())
            fo.write(json.dumps(g) + "\n")
            kept += 1
    print(f"games with exact-score and moneyline books: {kept} -> {out}", flush=True)


# ── the model and the arms (shared with the agent) ───────────────────────────

def load_games(path: str) -> list[dict]:
    out = []
    with gzip.open(path, "rt") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def as_market(mk: dict, which: str) -> dict:
    """A recorded market in the shape prediction.py reads a live one."""
    b = mk.get(which)
    book = None
    if b:
        book = {"bid": b[0], "bid_size": b[1], "ask": b[2], "ask_size": b[3],
                "bid_usd3": b[4], "ask_usd3": b[5]}
    outs = mk.get("outcomes")
    if isinstance(outs, str):
        try:
            outs = json.loads(outs.replace("'", '"'))
        except ValueError:
            outs = None
    return {"cid": mk["cid"], "family": mk.get("family"), "line": mk.get("line"),
            "question": mk.get("question") or "", "outcomes": outs or [],
            "tok0": mk.get("tok0"), "tok1": mk.get("tok1"), "book": book,
            "winner": mk.get("winner")}


def boot(values, groups, B: int = 2000, seed: int = 7):
    import numpy as np
    values, groups = np.asarray(values, float), np.asarray(groups)
    uniq, inv = np.unique(groups, return_inverse=True)
    sums = np.bincount(inv, weights=values, minlength=len(uniq))
    cnts = np.bincount(inv, minlength=len(uniq)).astype(float)
    rng = np.random.default_rng(seed)
    stats = []
    for _ in range(B):
        k = rng.integers(0, len(uniq), len(uniq))
        stats.append(sums[k].sum() / max(cnts[k].sum(), 1))
    lo, hi = np.percentile(stats, [5, 95])
    return float(values.mean()), float(lo), float(hi)


def report(path: str) -> None:
    import numpy as np
    sys.path.insert(0, AGENT)
    import prediction as pdx

    games = load_games(path)
    rows, skipped, fitted = [], defaultdict(int), []
    for g in games:
        ko = _ts(g["kickoff"])
        mks = [as_market(mk, "entry") for mk in g["markets"]]
        close = {mk["cid"]: as_market(mk, "close")["book"] for mk in g["markets"]}
        pred = pdx.predict(g["group"], mks, model="M0")
        if pred.get("skip"):
            skipped[pred["skip"]] += 1
            continue
        pred1 = pdx.predict(g["group"], mks, model="M1")
        fitted.append((g, pred, pred1))
        half = "test" if ko >= TEST_FROM else "disc"
        for c in pred["cells"]:
            w = c["winner"]
            if w is None:
                continue
            for side in ("yes", "no"):
                px = c[side]
                if px is None:
                    continue
                won = (w == 0) if side == "yes" else (w == 1)
                cl = close.get(c["cid"])
                cmid = None
                if cl and cl.get("bid") is not None and cl.get("ask") is not None:
                    cmid = (cl["bid"] + cl["ask"]) / 2
                    if side == "no":
                        cmid = 1 - cmid
                rows.append({"game": g["group"] + g["kickoff"], "half": half, "side": side,
                             "kind": c["kind"], "score": c["label"], "q": px["q"],
                             "ask": px["ask"], "cost": px["cost"], "r": px["r"],
                             "gate": px["gate"], "won": won, "rank": c["rank"],
                             "pl": (1 / px["cost"] - 1) if won else -1.0,
                             "clv": (cmid / px["ask"] - 1) if cmid else None,
                             "q1": next((x["yes" if side == "yes" else "no"]["q"]
                                         for x in pred1.get("cells", []) if x["cid"] == c["cid"]
                                         and x[side] is not None), None) if not pred1.get("skip") else None})
    print(f"games with exact-score books: {len(games)}; fitted {len(fitted)}; skipped {dict(skipped)}")
    print(f"cells x sides with a price and a result: {len(rows)}")

    def arm(name, sel, cap=None):
        for half in ("disc", "test"):
            sub = [r for r in rows if r["half"] == half and sel(r)]
            if cap:
                by = defaultdict(list)
                for r in sub:
                    by[r["game"]].append(r)
                sub = [r for v in by.values() for r in sorted(v, key=lambda x: -x["r"])[:cap]]
            if not sub:
                print(f"  {name:28s} {half}: none")
                continue
            m, lo, hi = boot([r["pl"] for r in sub], [r["game"] for r in sub])
            wins = sum(r["won"] for r in sub)
            exp = sum(r["q"] for r in sub)
            imp = sum(r["ask"] for r in sub)
            clv = [r["clv"] for r in sub if r["clv"] is not None]
            print(f"  {name:28s} {half}: n={len(sub):5d} games={len({r['game'] for r in sub}):4d} "
                  f"yield {m*100:+6.2f}% [{lo*100:+6.2f}, {hi*100:+6.2f}]  wins {wins} "
                  f"model {exp:.1f} ask {imp:.1f}  clv {np.mean(clv)*100 if clv else float('nan'):+.2f}%")

    g_ok = lambda r: r["gate"]  # noqa: E731
    print("\nPRIMARY")
    arm("YES10 (cap 2/game)", lambda r: g_ok(r) and r["side"] == "yes" and 0.02 <= r["ask"] <= 0.50 and r["r"] >= 0.10, 2)
    arm("NO2 (cap 2/game)", lambda r: g_ok(r) and r["side"] == "no" and 0.50 <= r["ask"] <= 0.98 and r["r"] >= 0.02, 2)
    arm("HEAD (Grok way)", lambda r: g_ok(r) and r["side"] == "yes" and r["rank"] == 1 and r["kind"] != "other")
    print("\nSECONDARY (no claim)")
    for t in (0.0, 0.05, 0.20, 0.30):
        arm(f"YES r>={t:.0%}", lambda r, t=t: g_ok(r) and r["side"] == "yes" and 0.02 <= r["ask"] <= 0.50 and r["r"] >= t)
    for t in (0.0, 0.01, 0.04):
        arm(f"NO r>={t:.0%}", lambda r, t=t: g_ok(r) and r["side"] == "no" and 0.50 <= r["ask"] <= 0.98 and r["r"] >= t)
    for kind in ("draw", "a", "b", "other"):
        arm(f"YES10 kind={kind}", lambda r, k=kind: g_ok(r) and r["side"] == "yes" and r["kind"] == k and 0.02 <= r["ask"] <= 0.50 and r["r"] >= 0.10)
        arm(f"NO2 kind={kind}", lambda r, k=kind: g_ok(r) and r["side"] == "no" and r["kind"] == k and 0.50 <= r["ask"] <= 0.98 and r["r"] >= 0.02)
    for lo_, hi_ in ((0.02, 0.06), (0.06, 0.12), (0.12, 0.50)):
        arm(f"YES10 ask {lo_}-{hi_}", lambda r, a=lo_, b=hi_: g_ok(r) and r["side"] == "yes" and a <= r["ask"] < b and r["r"] >= 0.10)
    arm("YES10 by M1", lambda r: g_ok(r) and r["side"] == "yes" and r["q1"] is not None and 0.02 <= r["ask"] <= 0.50 and r["q1"] / r["cost"] - 1 >= 0.10)

    print("\nCALIBRATION, gated Yes cells (who is right when they disagree)")
    for half in ("disc", "test"):
        sub = [r for r in rows if r["half"] == half and r["side"] == "yes" and r["gate"]]
        for lo_, hi_ in ((-1, -0.2), (-0.2, -0.05), (-0.05, 0.05), (0.05, 0.2), (0.2, 9)):
            s = [r for r in sub if lo_ <= r["q"] / r["ask"] - 1 < hi_]
            if s:
                print(f"  {half} model/ask-1 in [{lo_:+.2f},{hi_:+.2f}): n={len(s):5d} won {sum(r['won'] for r in s):5d} "
                      f"model {sum(r['q'] for r in s):8.1f} ask {sum(r['ask'] for r in s):8.1f}")
    ll = defaultdict(list)
    for r in rows:
        if r["side"] == "yes" and r["gate"]:
            y = 1.0 if r["won"] else 0.0
            for nm, p in (("model", r["q"]), ("ask", r["ask"])):
                p = min(max(p, 0.005), 0.995)
                ll[(r["half"], nm)].append(-(y * np.log(p) + (1 - y) * np.log(1 - p)))
    for k, v in sorted(ll.items()):
        print(f"  log loss {k}: {np.mean(v):.5f} (n={len(v)})")


def allmarkets(path: str) -> None:
    import numpy as np
    import psycopg2
    sys.path.insert(0, AGENT)
    import prediction as pdx
    import prediction_form as pf

    conn = psycopg2.connect(os.environ["DATABASE_URL"].replace(":5432/", ":6543/"))
    try:
        with conn.cursor() as cur:
            cur.execute("BEGIN READ ONLY")
        rows_db = pf.load_results(conn)
        conn.rollback()
    finally:
        conn.close()
    idx, fm = pf.ResultIndex(rows_db), pf.FormModels(rows_db)
    games = load_games(path)
    out, stats = [], defaultdict(int)
    ll = defaultdict(list)
    for k, g in enumerate(games):
        ko = _ts(g["kickoff"])
        mks = [as_market(mk, "entry") for mk in g["markets"]]
        pred = pdx.predict(g["group"], mks)
        if pred.get("skip"):
            continue
        stats["market"] += 1
        preds = {"market": pred}
        hit = idx.match(g["group"], ko)
        if hit:
            stats["matched"] += 1
            lam_f = fm.lambdas(hit[0], hit[1], pf.week_of(ko))
            if lam_f:
                stats["form"] += 1
                preds["form"] = pf.with_matrix(pred, *lam_f)
                preds["blend"] = pf.with_matrix(pred, *pf.blend((pred["la"], pred["lb"], pred["rho"]), lam_f, 0.5))
        half = "test" if ko >= TEST_FROM else "disc"
        has_form = "form" in preds
        for name, p in preds.items():
            for sd in pdx.price_all(p, mks):
                if sd["winner"] is None:
                    continue
                won = sd["winner"] == sd["outcome"]
                if has_form and sd["outcome"] == 0 and sd["kind"] in ("result", "goals", "btts"):
                    bk = next((x["book"] for x in mks if x["cid"] == sd["cid"]), None)
                    mid = pdx.mid(bk, 0.04)
                    if mid is not None:
                        y = 1.0 if won else 0.0
                        for nm, q in ((name, sd["q"]), ("book mid", mid)):
                            if nm == "book mid" and name != "market":
                                continue
                            q = min(max(q, 0.005), 0.995)
                            ll[(half, sd["kind"], nm)].append(-(y * np.log(q) + (1 - y) * np.log(1 - q)))
                if not sd["gate"] or not 0.02 <= sd["ask"] <= 0.95:
                    continue
                out.append({"model": name, "game": g["group"] + g["kickoff"], "half": half, "form": has_form,
                            "kind": sd["kind"], "label": sd["label"], "r": sd["r"], "won": won,
                            "pl": (1 / sd["cost"] - 1) if won else -1.0})
        if k % 1000 == 0:
            print(f"  {k}/{len(games)} {dict(stats)}", flush=True)
    print(f"games fitted from the market {stats['market']}, matched to a result {stats['matched']}, "
          f"form-predicted {stats['form']}")

    def best(sub, t):
        by = {}
        for r in sub:
            if r["r"] >= t and (r["game"] not in by or r["r"] > by[r["game"]]["r"]):
                by[r["game"]] = r
        return list(by.values())

    def line(name, picks):
        for half in ("disc", "test"):
            s = [r for r in picks if r["half"] == half]
            if not s:
                print(f"  {name:34s} {half}: none")
                continue
            m, lo, hi = boot([r["pl"] for r in s], [r["game"] for r in s])
            print(f"  {name:34s} {half}: n={len(s):5d} yield {m*100:+6.2f}% [{lo*100:+6.2f}, {hi*100:+6.2f}]"
                  f"  won {sum(r['won'] for r in s)}")

    print("\nPRIMARY: BEST(3%) on the games FORM can predict")
    for name in ("market", "form", "blend"):
        line(f"BEST3 {name}", best([r for r in out if r["model"] == name and r["form"]], 0.03))
    print("\nSECONDARY (no claim)")
    line("BEST3 market, every game", best([r for r in out if r["model"] == "market"], 0.03))
    for t in (0.05, 0.10):
        for name in ("market", "form", "blend"):
            line(f"BEST{int(t*100)} {name}", best([r for r in out if r["model"] == name and r["form"]], t))
    for kind in ("result", "goals", "btts", "team_goals", "handicap", "score"):
        for name in ("market", "form", "blend"):
            line(f"BEST3 {name} {kind}", best([r for r in out if r["model"] == name and r["form"]
                                               and r["kind"] == kind], 0.03))
    print("\nLOG LOSS, outcome 0 of result / goals / btts markets, games FORM predicts")
    for key in sorted(ll):
        print(f"  {key}: {np.mean(ll[key]):.5f} (n={len(ll[key])})")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--data", required=True)
    e.add_argument("--out", required=True)
    r = sub.add_parser("report")
    r.add_argument("--games", required=True)
    am = sub.add_parser("allmarkets")
    am.add_argument("--games", required=True)
    a = ap.parse_args()
    if a.cmd == "extract":
        extract(a.data, a.out)
    elif a.cmd == "allmarkets":
        allmarkets(a.games)
    else:
        report(a.games)


if __name__ == "__main__":
    main()
