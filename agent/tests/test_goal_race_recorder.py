"""goal_race_recorder: which games are followed, how connections are planned, and
that every row keeps the moment its message came off the socket."""
import asyncio
import gzip
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import goal_race_recorder as grr  # noqa: E402
import tail_recorder as tr  # noqa: E402


def market(fam, tok0, tok1, **kw):
    return {"sportsMarketType": fam, "clobTokenIds": json.dumps([tok0, tok1]),
            "outcomes": json.dumps(kw.pop("outs", ["Yes", "No"])), "conditionId": "0x" + tok0,
            "question": kw.pop("q", fam), "gameStartTime": "2026-11-27 19:30:00+00",
            "secondsDelay": 1, **kw}


MAIN = {"gameId": 7, "title": "Werder vs. Gladbach", "startTime": "2026-11-27T19:30:00Z",
        "teams": [{"name": "Gladbach", "ordering": "away"}, {"name": "Werder", "ordering": "home"}],
        "markets": [market("moneyline", "1", "2", groupItemTitle="Werder"),
                    market("moneyline", "3", "4", groupItemTitle="Draw (Werder vs. Gladbach)")]}
MORE = {"gameId": 7, "title": "Werder vs. Gladbach - More Markets", "startTime": "2026-11-27T19:30:00Z",
        "markets": [market("totals", "5", "6", line=2.5, outs=["Over", "Under"]),
                    market("spreads", "7", "8"),                            # not a kept family
                    market("totals", "9", "10", line=3.5, closed=True),     # closed
                    market("both_teams_to_score", "11", "12")]}
NO_GAME = {"title": "Who wins the league?", "markets": [market("moneyline", "13", "14")]}


class Page:
    def __init__(self, rows, status=200):
        self.rows, self.status_code = rows, status

    def json(self):
        return self.rows


class Session:
    def __init__(self, pages):
        self.pages, self.calls = list(pages), []

    def get(self, url, params=None, timeout=None):
        self.calls.append(params)
        return self.pages.pop(0)


def test_gamma_times():
    t = datetime(2026, 11, 27, 19, 30, tzinfo=timezone.utc).timestamp()
    assert grr._ts("2026-11-27T19:30:00Z") == t
    assert grr._ts("2026-11-27 19:30:00+00") == t
    assert grr._ts("2026-11-27T19:30:00.000Z") == t
    assert grr._ts("2026-11-27T19:30:00") == t
    assert grr._ts(None) is None and grr._ts("soon") is None


def test_listing_keeps_the_families_and_both_sides():
    s = Session([Page([MAIN, MORE, NO_GAME])])
    games = grr.list_games(s, datetime(2026, 11, 27, 20, 0, tzinfo=timezone.utc))
    assert list(games) == ["g:7"]
    rows = games["g:7"]
    assert [(m["fam"], m["tok0"]) for m in rows] == [
        ("moneyline", "1"), ("moneyline", "3"), ("totals", "5"), ("both_teams_to_score", "11")]
    # the sides come from Gamma's team ordering, never from the title, and reach every market
    assert {(m["home"], m["away"]) for m in rows} == {("Werder", "Gladbach")}
    assert rows[0]["item"] == "Werder" and rows[2]["line"] == 2.5 and rows[0]["delay"] == 1
    p = s.calls[0]
    assert p["end_date_min"] == "2026-11-27T16:30:00Z" and p["end_date_max"] == "2026-11-27T20:10:00Z"


def test_a_failed_listing_is_none_not_empty():
    assert grr.list_games(Session([Page([], status=503)]), datetime.now(timezone.utc)) is None
    assert grr.list_games(Session([Page({"error": 1})]), datetime.now(timezone.utc)) is None


def toks(n, tag):
    return [{"tok0": f"{tag}{k}a", "tok1": f"{tag}{k}b"} for k in range(n)]


def test_plan_never_splits_a_game_and_skips_what_is_followed(monkeypatch):
    monkeypatch.setattr(grr, "CHUNK", 12)
    games = {"g:1": toks(3, "a"), "g:2": toks(3, "b"), "g:3": toks(7, "c"), "g:4": toks(1, "d")}
    batches, stale = grr.plan(games, [{"g:4"}], {}, 0)
    assert [gs for gs, _ in batches] == [["g:1", "g:2"], ["g:3"]]      # 6+6 fit in 12; g:3 alone is 14
    assert len(batches[1][1]) == 14 and stale == []


def test_plan_keeps_an_ended_game_for_the_whistle_window_then_closes_it():
    games = {"g:1": toks(1, "a"), "g:2": toks(1, "b")}
    slots = [{"g:1"}, {"g:2"}]
    now = 10_000.0
    _, stale = grr.plan(games, slots, {"g:1": now - 14 * 60}, now)
    assert stale == []
    _, stale = grr.plan(games, slots, {"g:1": now - 16 * 60}, now)
    assert stale == [0]
    # a connection closes only when none of its games is wanted
    _, stale = grr.plan(games, [{"g:1", "g:2"}], {"g:1": now - 16 * 60}, now)
    assert stale == []
    # a game that left the listing is unwanted
    _, stale = grr.plan({"g:2": games["g:2"]}, slots, {}, now)
    assert stale == [0]


def rows(root, day):
    out = []
    d = os.path.join(root, day)
    for name in sorted(os.listdir(d)):
        if name[:2].isdigit():
            with gzip.open(os.path.join(d, name), "rt") as f:
                out += [json.loads(x) for x in f if x.strip()]
    return out


def test_rows_carry_the_receive_time(tmp_path):
    rec = grr.Recorder(str(tmp_path))
    rec.tape.register([{"tok0": "1", "tok1": "2", "cid": "0x1", "game": "g:7"}])
    msg = {"gameId": 7, "leagueAbbreviation": "bun", "homeTeam": "Werder", "awayTeam": "Gladbach",
           "status": "InProgress", "score": "1-0", "elapsed": "23", "period": "1H", "live": True,
           "ended": False}
    rec.on_sports(msg, 1_795_800_000_123)
    rec.on_market({"event_type": "last_trade_price", "asset_id": "1", "price": "0.61", "size": "40",
                   "side": "BUY", "fee_rate_bps": "1000", "timestamp": "1795800000900"}, 1_795_800_000_950)
    rec.on_market({"event_type": "market_resolved", "market": "0x9", "assets_ids": ["88", "99"],
                   "winning_asset_id": "88", "timestamp": "1"}, 1)                 # not ours
    rec.on_market({"event_type": "market_resolved", "market": "0x1", "assets_ids": ["1", "2"],
                   "winning_asset_id": "2", "winning_outcome": "No", "timestamp": "5"}, 6)
    rec.tape.flush()
    got = rows(str(tmp_path), rec.tape.day)
    assert [r["k"] for r in got] == ["sp", "trade", "res"]
    assert got[0]["rt"] == 1_795_800_000_123 and got[0]["score"] == "1-0" and got[0]["gameId"] == 7
    assert got[1]["rt"] == 1_795_800_000_950 and got[1]["ts"] == 1_795_800_000_900
    assert got[2]["wi"] == 1 and got[2]["is"] == [0, 1] and got[2]["out"] == "No"


def test_the_end_is_kept_from_its_first_message(tmp_path):
    rec = grr.Recorder(str(tmp_path))
    rec.on_sports({"gameId": 7, "score": "2-1", "ended": False}, 1_000)
    assert rec.ended_at == {}
    rec.on_sports({"gameId": 7, "score": "2-1", "ended": True}, 5_000)
    rec.on_sports({"gameId": 7, "score": "2-1", "ended": True}, 9_000)
    assert rec.ended_at == {"g:7": 5.0}


def test_no_book_rows_when_the_disk_is_full(tmp_path, monkeypatch):
    rec = grr.Recorder(str(tmp_path))
    rec.tape.register([{"tok0": "1", "tok1": "2", "cid": "0x1", "game": "g:7"}])

    class Usage:
        free = 1e9
    monkeypatch.setattr(grr.shutil, "disk_usage", lambda p: Usage)
    rec.check_disk()
    rec.on_market({"event_type": "last_trade_price", "asset_id": "1", "price": "0.5", "size": "1",
                   "side": "BUY", "timestamp": "1"}, 2)
    rec.on_sports({"gameId": 7, "score": "0-0"}, 3)
    rec.tape.flush()
    assert [r["k"] for r in rows(str(tmp_path), rec.tape.day)] == ["note", "sp"]


def test_a_new_day_follows_the_same_tokens(tmp_path, monkeypatch):
    day1 = datetime(2026, 11, 27, 23, 59, 59, tzinfo=timezone.utc)
    day2 = datetime(2026, 11, 28, 0, 0, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(tr, "_clock", lambda: day1.timestamp())
    rec = grr.Recorder(str(tmp_path))
    rec.games = {"g:7": [{"tok0": "1", "tok1": "2", "cid": "0x1", "game": "g:7"}]}
    rec.slots = [{"games": {"g:7"}, "stop": None, "task": None}]
    rec.reregister()
    assert rec.tape.index == {"1": 0, "2": 1}
    monkeypatch.setattr(tr, "_clock", lambda: day2.timestamp())
    rec.on_market({"event_type": "last_trade_price", "asset_id": "1", "price": "0.5", "size": "1",
                   "side": "BUY", "timestamp": "1"}, 2)
    assert rec.tape.index == {}                       # the new day starts empty: that row was lost
    rec.reregister()
    rec.on_market({"event_type": "last_trade_price", "asset_id": "2", "price": "0.5", "size": "1",
                   "side": "BUY", "timestamp": "1"}, 3)
    rec.tape.flush()
    assert [(r["k"], r["i"]) for r in rows(str(tmp_path), "2026-11-28")] == [("trade", 1)]
    with gzip.open(os.path.join(str(tmp_path), "2026-11-28", "meta.jsonl.gz"), "rt") as f:
        assert [json.loads(x)["tok"] for x in f] == ["1", "2"]


def test_refresh_opens_closes_and_never_reopens(tmp_path, monkeypatch):
    opened = []

    async def fake_market(rec, tokens, stop):
        opened.append(tokens)
        await stop.wait()

    monkeypatch.setattr(grr, "market", fake_market)
    games = {"g:1": [{"tok0": "1", "tok1": "2", "cid": "0x1", "game": "g:1"}],
             "g:2": [{"tok0": "3", "tok1": "4", "cid": "0x3", "game": "g:2"}]}

    async def go():
        rec = grr.Recorder(str(tmp_path))
        rec.refresh(games)
        await asyncio.sleep(0)
        assert len(rec.slots) == 1 and opened == [["1", "2", "3", "4"]]
        later = dict(games, **{"g:3": [{"tok0": "5", "tok1": "6", "cid": "0x5", "game": "g:3"}]})
        rec.refresh(later)                                  # a kick-off: a second connection, the first untouched
        await asyncio.sleep(0)
        assert len(rec.slots) == 2 and opened[1] == ["5", "6"]
        rec.refresh({"g:3": later["g:3"]})                  # g:1 and g:2 left the listing
        await asyncio.sleep(0)
        assert [s["games"] for s in rec.slots] == [{"g:3"}]
        assert set(rec.tape.index) == {"1", "2", "3", "4", "5", "6"}
        for s in rec.slots:
            s["stop"].set()
        await asyncio.gather(*(s["task"] for s in rec.slots))
        rec.tape.close()

    asyncio.run(go())


def test_only_the_first_token_of_a_mirrored_change_is_kept(tmp_path):
    rec = grr.Recorder(str(tmp_path))
    rec.register([{"tok0": "1", "tok1": "2", "cid": "0x1", "game": "g:7"}])
    rec.on_market({"event_type": "price_change", "timestamp": "10", "price_changes": [
        {"asset_id": "1", "price": "0.40", "size": "50", "side": "BUY", "best_bid": "0.40", "best_ask": "0.42"},
        {"asset_id": "2", "price": "0.60", "size": "50", "side": "SELL", "best_bid": "0.58", "best_ask": "0.60"}]}, 11)
    rec.on_market({"event_type": "price_change", "timestamp": "12", "price_changes": [
        {"asset_id": "2", "price": "0.61", "size": "5", "side": "SELL", "best_bid": "0.58", "best_ask": "0.60"}]}, 13)
    rec.on_market({"event_type": "book", "asset_id": "2", "timestamp": "14", "bids": [], "asks": []}, 15)
    rec.on_market({"event_type": "last_trade_price", "asset_id": "2", "price": "0.6", "size": "3",
                   "side": "BUY", "timestamp": "16"}, 17)
    rec.tape.flush()
    got = rows(str(tmp_path), rec.tape.day)
    assert [(r["k"], r["i"]) for r in got] == [("pc", 0), ("trade", 1)]


def test_a_game_the_feed_never_mentions_is_dropped_after_the_grace(monkeypatch):
    games = {"g:1": toks(1, "a"), "g:2": toks(1, "b"), "g:3": toks(1, "c")}
    ko = {"g:1": 1_000.0, "g:2": 1_000.0, "g:3": 1_000.0}
    seen = {"g:2": 1_500.0}
    now = 1_000.0 + grr.COVER_GRACE_S + 1
    batches, _ = grr.plan(games, [], {}, now, seen, ko, sports_since=0.0)
    assert [gs for gs, _ in batches] == [["g:2"]]
    # the feed came up late: it has not watched long enough to say
    batches, _ = grr.plan(games, [], {}, now, seen, ko, sports_since=now - 60)
    assert [gs for gs, _ in batches] == [["g:1", "g:2", "g:3"]]
    # never connected: nothing is dropped for coverage
    batches, _ = grr.plan(games, [], {}, now, seen, ko, sports_since=None)
    assert len(batches[0][0]) == 3


def test_live_games_the_listing_missed_are_looked_up(tmp_path):
    rec = grr.Recorder(str(tmp_path))
    rec.on_sports({"gameId": 5, "score": "0-0", "live": True, "ended": False}, 1_000_000)
    rec.on_sports({"gameId": 6, "score": "1-1", "live": True, "ended": False}, 1_000_000)
    rec.on_sports({"gameId": 7, "score": "1-1", "live": True, "ended": False}, 1_000_000)
    rec.on_sports({"gameId": 8, "score": "2-0", "live": False, "ended": True}, 1_000_000)
    rec.on_sports({"gameId": 9, "score": "1-0", "period": "2H", "live": True, "ended": False}, 1_000_000)
    listing = {"g:7": toks(1, "x")}
    assert rec.to_look_up(listing, 1_100) == ["g:9", "g:5", "g:6"]     # the soccer-looking one first
    del rec.live["g:9"]
    saudi = {"gameId": 5, "title": "Qadisiyah vs. Fayha", "startTime": "2026-11-05T17:30:00Z",
             "tags": [{"slug": "sports"}, {"slug": "soccer"}],
             "teams": [{"name": "Qadisiyah", "ordering": "home"}, {"name": "Fayha", "ordering": "away"}],
             "markets": [market("moneyline", "51", "52", groupItemTitle="Qadisiyah")]}
    esport = {"gameId": 6, "title": "Team A vs. Team B", "tags": [{"slug": "esports"}],
              "markets": [market("moneyline", "61", "62")]}
    found, rest = grr.lookup_games(Session([Page([saudi]), Page([esport])]), ["g:5", "g:6"])
    assert list(found) == ["g:5"] and found["g:5"][0]["home"] == "Qadisiyah" and rest == {"g:6": "none"}
    _, rest = grr.lookup_games(Session([Page([], status=500)]), ["g:9"])
    assert rest == {"g:9": "error"}
    rec.add_lookups(found, {"g:6": "none"}, 1_100)
    assert rec.to_look_up(listing, 1_200) == []                     # found, or not soccer
    merged = rec.merged(listing, 1_200)
    assert set(merged) == {"g:5", "g:7"}
    assert "g:5" not in rec.merged(listing, 1_000 + grr.EXTRA_KEEP_S + 1)   # the feed went quiet
