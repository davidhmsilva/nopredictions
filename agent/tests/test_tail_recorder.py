"""tail_recorder: events become compact rows keyed by the day's token index."""
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tail_recorder as tr  # noqa: E402

MKT = {"tok0": "111", "tok1": "222", "cid": "0xabc", "game": "g:1", "fam": "totals",
       "q": "A vs. B: O/U 3.5", "outs": ["Over", "Under"], "ko": "2026-11-27T20:00:00Z", "title": "A vs. B"}


def rows(tmp, tape):
    tape.flush()
    out = []
    for name in os.listdir(os.path.join(tmp, tape.day)):
        if name[:2].isdigit():
            with gzip.open(os.path.join(tmp, tape.day, name), "rt") as f:
                out += [json.loads(x) for x in f if x.strip()]
    return out


def test_events_to_rows(tmp_path):
    tmp = str(tmp_path)
    tape = tr.Tape(tmp)
    tape.register([MKT])
    assert tape.index == {"111": 0, "222": 1}
    tr.handle(tape, {"event_type": "book", "asset_id": "111", "timestamp": "1787372519524",
                     "bids": [{"price": "0.40", "size": "10"}, {"price": "0.42", "size": "5"}],
                     "asks": [{"price": "0.47", "size": "7"}, {"price": "0.45", "size": "3"}]})
    tr.handle(tape, {"event_type": "price_change", "timestamp": "1787372520000", "price_changes": [
        {"asset_id": "111", "price": "0.43", "size": "20", "side": "BUY", "best_bid": "0.43", "best_ask": "0.45"},
        {"asset_id": "999", "price": "0.5", "size": "1", "side": "BUY", "best_bid": "0.5", "best_ask": "0.6"}]})
    tr.handle(tape, {"event_type": "last_trade_price", "asset_id": "222", "price": "0.55", "size": "9.5",
                     "fee_rate_bps": "500", "side": "BUY", "timestamp": "1787372547160"})
    tr.handle(tape, {"event_type": "last_trade_price", "asset_id": "999", "price": "0.5", "size": "1",
                     "side": "SELL", "timestamp": "1"})
    got = rows(tmp, tape)
    kinds = [r["k"] for r in got]
    assert kinds == ["book", "pc", "trade"]                      # the unknown token is dropped twice
    book = got[0]
    assert book["i"] == 0 and book["b"][0] == [0.42, 5.0] and book["a"][0] == [0.45, 3.0]   # best first
    assert got[1] == {**got[1], "i": 0, "p": 0.43, "s": 20.0, "side": "BUY", "bb": 0.43, "ba": 0.45}
    assert got[2]["i"] == 1 and got[2]["p"] == 0.55 and got[2]["side"] == "BUY" and got[2]["fee"] == 500
    tape.close()


def test_restart_keeps_the_day_index(tmp_path):
    tmp = str(tmp_path)
    t1 = tr.Tape(tmp)
    t1.register([MKT])
    t1.close()
    t2 = tr.Tape(tmp)
    other = dict(MKT, tok0="333", tok1="444", cid="0xdef")
    t2.register([MKT, other])
    assert t2.index == {"111": 0, "222": 1, "333": 2, "444": 3}
    with gzip.open(os.path.join(tmp, t2.day, "meta.jsonl.gz"), "rt") as f:
        assert [json.loads(x)["i"] for x in f] == [0, 1, 2, 3]   # nothing written twice
    t2.close()


def test_settle_asks_gamma_for_closed_markets(tmp_path, monkeypatch):
    tmp = str(tmp_path)
    tape = tr.Tape(tmp)
    tape.register([MKT])
    tape.close()
    seen = []

    class R:
        status_code = 200

        def json(self):
            return [{"conditionId": "0xabc", "closed": True, "outcomePrices": '["0", "1"]'}]

    class S:
        def get(self, url, params=None, timeout=None):
            seen.append(dict(params))
            return R()

    monkeypatch.setattr(tr.requests, "Session", lambda: S())
    monkeypatch.setattr(tr.time, "sleep", lambda s: None)
    tr.settle(tmp, days_back=0)
    assert seen and seen[0].get("closed") == "true"
    with gzip.open(os.path.join(tmp, tape.day, "outcomes.jsonl.gz"), "rt") as f:
        assert [json.loads(x) for x in f] == [{"cid": "0xabc", "win0": 0}]
