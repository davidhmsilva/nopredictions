"""goal_race_report: goals from the sports messages, the book around each, the verdict."""
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import goal_race_report as rep  # noqa: E402

META = [
    {"i": 0, "tok": "a", "side": 0, "game": "g:7", "fam": "moneyline", "item": "Werder", "outs": ["Yes", "No"]},
    {"i": 1, "tok": "b", "side": 1, "game": "g:7", "fam": "moneyline", "item": "Werder", "outs": ["Yes", "No"]},
    {"i": 2, "tok": "c", "side": 0, "game": "g:7", "fam": "moneyline", "item": "Gladbach", "outs": ["Yes", "No"]},
    {"i": 4, "tok": "e", "side": 0, "game": "g:7", "fam": "totals", "line": 0.5, "outs": ["Over", "Under"]},
    {"i": 5, "tok": "f", "side": 0, "game": "g:7", "fam": "totals", "line": 1.5, "outs": ["Over", "Under"]},
    {"i": 6, "tok": "g", "side": 0, "game": "g:7", "fam": "both_teams_to_score", "outs": ["Yes", "No"]},
]


def sp(t, score, el):
    return {"k": "sp", "rt": int(t * 1000), "gameId": 7, "leagueAbbreviation": "bun", "homeTeam": "Werder",
            "awayTeam": "Gladbach", "score": score, "elapsed": str(el), "period": "1H", "live": True,
            "ended": False}


def pc(t, i, p, s, side, bb, ba):
    return {"k": "pc", "rt": int(t * 1000), "i": i, "ts": int(t * 1000) - 40, "p": p, "s": s, "side": side,
            "bb": bb, "ba": ba}


ROWS = [
    {"k": "book", "rt": 1_000_000, "i": 0, "ts": 0, "b": [[0.40, 100]], "a": [[0.42, 200], [0.44, 100]]},
    {"k": "book", "rt": 1_000_000, "i": 4, "ts": 0, "b": [[0.53, 50]], "a": [[0.55, 100]]},
    sp(1000.5, "0-0", 20),
    sp(1060, "0-0", 21),
    sp(1100, "1-0", 22),                                   # t0: Werder score
    {"k": "trade", "rt": 1_101_500, "i": 0, "ts": 1_101_460, "p": 0.44, "s": 100, "side": "BUY", "fee": 1000},
    pc(1102.0, 0, 0.42, 0.0, "SELL", 0.40, 0.44),          # the old ask goes
    dict(pc(1103.5, 0, 0.60, 50.0, "BUY", 0.60, 0.62), ts=1_102_960),   # repriced at +3 s on the
                                                            # exchange's clock, read 0.5 s late
    pc(1104.0, 4, 0.55, 0.0, "SELL", 0.98, 0.99),          # the decided Over's cheap ask goes at +4 s
    sp(1160, "1-0", 23),
    {"k": "note", "rt": 1_160_100, "lag_ms": 3.5, "n": 120},
    sp(1230, "1-0", 24),
]


def write_day(tmp, rows=ROWS, meta=META):
    """Market rows in 18.jsonl.gz, sports rows in sp-18.jsonl.gz, as the recorder writes them."""
    d = os.path.join(tmp, "2026-11-28")
    os.makedirs(d)
    with gzip.open(os.path.join(d, "meta.jsonl.gz"), "wt") as f:
        for m in meta:
            f.write(json.dumps(m) + "\n")
    with gzip.open(os.path.join(d, "18.jsonl.gz"), "wt") as f:
        for r in rows:
            if r["k"] != "sp":
                f.write(json.dumps(r) + "\n")
    with gzip.open(os.path.join(d, "sp-18.jsonl.gz"), "wt") as f:
        for r in rows:
            if r["k"] == "sp":
                f.write(json.dumps(r) + "\n")
    return d


def test_a_goal_measured_on_the_scorer_and_the_decided_over(tmp_path):
    goals, extra = rep.measure_day(write_day(str(tmp_path)))
    assert len(goals) == 1
    g = goals[0]
    assert g["side"] == "home" and g["team"] == "Werder" and g["old"] == [0, 0] and g["new"] == [1, 0]
    assert g["primary"] and not g["reverted"]
    assert abs(g["mid_pre"] - 0.41) < 1e-9 and abs(g["mid_post"] - 0.61) < 1e-9
    assert g["lead_s"] == 3.0                               # the score message came 3 s before the reprice
    assert g["lead_rt"] == 3.5                              # on our late receive time it looks 0.5 s later
    assert g["stale_usd"] == 128.0                          # 0.42 x 200 + 0.44 x 100 still there at +1.3 s
    edge = (0.61 - 0.42 - rep.fee(0.42)) * 200 + (0.61 - 0.44 - rep.fee(0.44)) * 100
    assert abs(g["stale_edge_usd"] - round(edge, 2)) < 1e-6
    assert g["taken_after_usd"] == 44.0 and g["taken_after_first_s"] == 1.5
    assert g["over"]["usd_arrive"] == 55.0 and g["over"]["gone_s"] == 4.0
    assert "btts" not in g                                  # Gladbach have not scored
    assert extra["lag_ms"] == [3.5] and extra["feed_ms"] == [40] and extra["off_ms"] == [40]


def test_reverted_jumps_and_stale_previous_messages():
    games = {"g:7"}
    rows = [sp(1000, "0-0", 1), sp(1050, "1-0", 2), sp(1200, "0-0", 4),     # a goal taken back (VAR)
            sp(1300, "2-0", 5),                                           # two at once: not one goal
            sp(1700, "3-0", 12)]                                          # the previous message is 400 s old
    goals, skipped = rep.find_goals(rows, games)
    assert [(x["new"], x["reverted"]) for x in goals] == [((1, 0), True)]
    assert skipped == {"score went down (a correction)": 1, "score jump not one goal": 1,
                       "previous message too old": 1}


def test_the_verdict_needs_enough_goals_and_games():
    few = [{"game": f"g:{k}", "lead_s": 5.0} for k in range(20)]
    assert rep.verdict(few).startswith("NOT ENOUGH DATA YET")
    early = [{"game": f"g:{k % 60}", "lead_s": 2.0 + (k % 7) * 0.1} for k in range(150)]
    assert rep.verdict(early).startswith("PASS")
    late = [{"game": f"g:{k % 60}", "lead_s": -3.0 + (k % 5) * 0.2} for k in range(150)]
    assert rep.verdict(late).startswith("FAIL")
    close = [{"game": f"g:{k % 60}", "lead_s": 0.5 + (k % 3) * 0.1} for k in range(150)]
    assert rep.verdict(close).startswith("INCONCLUSIVE")


def test_report_prints(tmp_path):
    goals, extra = rep.measure_day(write_day(str(tmp_path)))
    text = rep.report(goals, extra)
    assert "VERDICT  NOT ENOUGH DATA YET" in text and "decided: Over line just crossed" in text


def test_a_late_feed_stays_in_the_sample_with_a_negative_lead(tmp_path):
    late = [
        {"k": "book", "rt": 1_000_000, "i": 0, "ts": 999_960, "b": [[0.40, 100]], "a": [[0.42, 200]]},
        sp(1000.5, "0-0", 20),
        sp(1060, "0-0", 21),
        pc(1070.0, 0, 0.60, 50.0, "BUY", 0.60, 0.62),   # the book reprices 30 s before the feed says so
        sp(1100, "1-0", 22),
        sp(1160, "1-0", 23),
        sp(1230, "1-0", 24),
    ]
    goals, _ = rep.measure_day(write_day(str(tmp_path), rows=late))
    g = goals[0]
    assert g["primary"] and g["lead_s"] == -30.0        # counted, and counted against the feed
    assert rep.verdict([dict(g, game=f"g:{k}") for k in range(120)]).startswith("FAIL")
