"""book_jump_test: the pre-registered H-BOOK-JUMP rule on a synthetic race tape."""
import gzip
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import book_jump_test as bj  # noqa: E402

KO = 1_795_900_000.0
KO_S = datetime.fromtimestamp(KO, timezone.utc).strftime("%Y-%m-%d %H:%M:%S+00")


def m(i, side, item, fam="moneyline", cid=None, game="g:7"):
    return {"i": i, "tok": f"t{i}", "side": side, "game": game, "fam": fam, "item": item,
            "cid": cid or f"0x{i}", "ko": KO_S, "title": "Werder vs. Gladbach", "outs": ["Yes", "No"]}


META = [m(0, 0, "Werder"), m(1, 1, "Werder", cid="0x0"), m(2, 0, "Gladbach"),
        m(4, 0, "Draw (Werder vs. Gladbach)"), m(6, 0, None, fam="totals"),
        m(8, 0, "Bochum", game="g:9", cid="0x8")]


def book(t, i, b, a):
    return {"i": i, "ts": int(t * 1000), "b": b, "a": a, "k": "book", "rt": int(t * 1000) + 20}


def pc(t, i, p, s, side, bb, ba):
    return {"i": i, "ts": int(t * 1000), "p": p, "s": s, "side": side, "bb": bb, "ba": ba, "k": "pc",
            "rt": int(t * 1000) + 20}


def sp(t, score, game=7):
    return {"gameId": game, "homeTeam": "Werder", "awayTeam": "Gladbach", "score": score, "live": True,
            "ended": False, "k": "sp", "rt": int(t * 1000)}


def write_day(tmp, rows, sports, outcomes=None, day="2026-11-28"):
    d = os.path.join(tmp, day)
    os.makedirs(d)
    with gzip.open(os.path.join(d, "meta.jsonl.gz"), "wt") as f:
        for x in META:
            f.write(json.dumps(x) + "\n")
    with gzip.open(os.path.join(d, "18.jsonl.gz"), "wt") as f:
        for r in sorted(rows, key=lambda r: r["rt"]):
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
    with gzip.open(os.path.join(d, "sp-18.jsonl.gz"), "wt") as f:
        for r in sports:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
    if outcomes:
        with gzip.open(os.path.join(d, "outcomes.jsonl.gz"), "wt") as f:
            for cid, w in outcomes.items():
                f.write(json.dumps({"cid": cid, "win0": w}) + "\n")
    return d


ROWS = [
    book(KO + 60, 0, [[0.40, 100]], [[0.42, 500]]),
    pc(KO + 100, 0, 0.41, 50, "BUY", 0.41, 0.42),
    pc(KO + 103, 0, 0.50, 80, "BUY", 0.50, 0.60),          # +9pp on the bid within 10 s: the trigger
    pc(KO + 104, 0, 0.52, 300, "SELL", 0.50, 0.52),        # the ask the entry takes at +1.3 s
    pc(KO + 150, 0, 0.58, 40, "BUY", 0.58, 0.60),
    pc(KO + 495, 0, 0.58, 40, "BUY", 0.58, 0.60),
    pc(KO + 500, 0, 0.70, 40, "BUY", 0.70, 0.72),          # another jump, inside the 10-minute cooldown
    book(KO + 60, 2, [[0.20, 50]], [[0.30, 50]]),          # a wide book: no sound low to jump from
    pc(KO + 105, 2, 0.35, 50, "BUY", 0.35, 0.37),
    book(KO - 100, 4, [[0.25, 10]], [[0.27, 10]]),         # the draw jumps before kick-off: not in play
    pc(KO - 95, 4, 0.35, 10, "BUY", 0.35, 0.37),
    pc(KO + 600, 6, 0.9, 1, "BUY", 0.9, 0.91),             # not a moneyline: never watched
]
SPORTS = [sp(KO + 50, "0-0"), sp(KO + 200, "1-0")]


def test_one_trigger_one_trade_and_its_exits(tmp_path):
    d = write_day(str(tmp_path), ROWS, SPORTS, outcomes={"0x0": 1})
    trades, counts = bj.run_day(d)
    assert counts == {"triggers": 1}
    assert len(trades) == 1
    tr = trades[0]
    assert tr["i"] == 0 and abs(tr["t"] - (KO + 103)) < 1e-6 and tr["bb_low"] == 0.41
    assert tr["ask_in"] == 0.52 and tr["ask_usd"] == 156.0 and tr["fills_50"]
    assert abs(tr["x30"] - bj.ret(0.52, 0.50)) < 1e-12               # +31.3 s: the book had not moved
    assert abs(tr["x120"] - bj.ret(0.52, 0.58)) < 1e-12
    assert abs(tr["x300"] - bj.ret(0.52, 0.58)) < 1e-12
    assert abs(tr["held"] - (1 - 0.52 - bj.fee(0.52)) / 0.52) < 1e-12  # a result pays no fee
    assert tr["goal_after"] is True and tr["goal_for"] is True        # Werder scored 97 s later


def test_entry_skipped_above_the_ask_cap(tmp_path):
    rows = [book(KO + 60, 8, [[0.80, 100]], [[0.82, 100]]),
            pc(KO + 100, 8, 0.81, 10, "BUY", 0.81, 0.82),
            pc(KO + 102, 8, 0.91, 10, "BUY", 0.91, 0.93),         # jumps to an ask of 0.93
            pc(KO + 200, 8, 0.95, 10, "BUY", 0.95, 0.96)]
    trades, counts = bj.run_day(write_day(str(tmp_path), rows, []))
    assert trades == [] and counts == {"triggers": 1, "ask above the cap at entry": 1}


def test_an_exit_with_no_bid_waits_for_the_first_bid(tmp_path):
    rows = [book(KO + 60, 0, [[0.40, 100]], [[0.42, 500]]),
            pc(KO + 100, 0, 0.41, 50, "BUY", 0.41, 0.42),
            pc(KO + 103, 0, 0.50, 80, "BUY", 0.50, 0.51),
            pc(KO + 200, 0, 0.50, 0, "BUY", 0, 0.60),              # the bid is gone before the +2 min exit
            pc(KO + 240, 0, 0.55, 10, "BUY", 0.55, 0.60),          # the first bid again, 15.7 s after it
            pc(KO + 900, 0, 0.55, 10, "BUY", 0.55, 0.60)]
    trades, _ = bj.run_day(write_day(str(tmp_path), rows, []))
    assert abs(trades[0]["x120"] - bj.ret(0.51, 0.55)) < 1e-12 and trades[0]["x120_bid"] == 0.55


def test_a_game_the_recorder_dropped_before_the_exit_is_left_out(tmp_path):
    note = {"games": 1, "new": [], "gone": ["g:7"], "conns": 1, "k": "note", "rt": int((KO + 130) * 1000)}
    trades, counts = bj.run_day(write_day(str(tmp_path), ROWS + [note], SPORTS))
    assert trades == [] and counts["the recorder dropped the game before the exit"] == 1


def test_the_verdict_reads_the_first_days_that_reach_the_sample():
    def rows(day, n, games, value):
        return [{"game": f"{day}:{k % games}", "x120": value} for k in range(n)]
    by_day = {"2026-11-27": rows("a", 500, 100, 0.5),                 # discovery: never counted
              "2026-11-28": rows("b", 150, 40, 0.02),
              "2026-11-29": rows("c", 80, 30, 0.03),
              "2026-11-30": rows("d", 300, 60, -0.5)}                  # after the sample: never overturns
    complete = set(by_day)
    used, text = bj.verdict_days(by_day, complete)
    assert used == ["2026-11-28", "2026-11-29"] and text.startswith("PASS")
    used, text = bj.verdict_days({"2026-11-28": rows("b", 150, 40, 0.02)}, {"2026-11-28"})
    assert text.startswith("NOT ENOUGH DATA YET")
    used, text = bj.verdict_days(by_day, {"2026-11-27"})              # nothing complete after discovery
    assert used == [] and text.startswith("NOT ENOUGH DATA YET")
