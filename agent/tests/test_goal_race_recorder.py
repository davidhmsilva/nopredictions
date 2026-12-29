"""goal_race_recorder: which games are followed, how connections are planned, and
that every row keeps the moment its message came off the socket."""
import asyncio
import gzip
import json
import os
import sys
import time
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


def test_new_games_go_to_the_fullest_connection_with_room():
    assert grr.pick_conn([], 40, chunk=100) is None                 # none yet: open one
    assert grr.pick_conn([50, 80, 10], 20, chunk=100) == 1          # 80 + 20 fits, and it is the fullest
    assert grr.pick_conn([50, 90, 10], 20, chunk=100) == 0
    assert grr.pick_conn([95, 99], 20, chunk=100) is None


def test_plan_keeps_an_ended_game_for_the_whistle_window_then_drops_it():
    games = {"g:1": toks(1, "a"), "g:2": toks(1, "b"), "g:3": toks(1, "c")}
    now = 10_000.0
    new, gone = grr.plan(games, {"g:1", "g:2"}, {"g:1": now - 14 * 60}, now)
    assert new == ["g:3"] and gone == []
    new, gone = grr.plan(games, {"g:1", "g:2"}, {"g:1": now - 16 * 60}, now)
    assert new == ["g:3"] and gone == ["g:1"]
    # a game that is not in the listing any more is dropped
    new, gone = grr.plan({"g:2": games["g:2"]}, {"g:1", "g:2"}, {}, now)
    assert new == [] and gone == ["g:1"]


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
    c = grr.Conn(rec)
    c.games["g:7"] = ["1", "2"]
    rec.conns = [c]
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


class FakeWS:
    def __init__(self):
        self.sent = []

    async def send(self, msg):
        self.sent.append(json.loads(msg))


def test_games_join_and_leave_an_open_connection(tmp_path, monkeypatch):
    started = []

    async def fake_market(conn):
        started.append(sorted(conn.tokens()))
        conn.ws = FakeWS()
        await conn.stop.wait()

    monkeypatch.setattr(grr, "market", fake_market)
    monkeypatch.setattr(grr, "CHUNK", 4)
    games = {"g:1": [{"tok0": "1", "tok1": "2", "cid": "0x1", "game": "g:1"}],
             "g:2": [{"tok0": "3", "tok1": "4", "cid": "0x3", "game": "g:2"}]}
    g3 = {"g:3": [{"tok0": "5", "tok1": "6", "cid": "0x5", "game": "g:3"}]}

    async def go():
        rec = grr.Recorder(str(tmp_path))
        await rec.refresh(games)                  # two games, 4 tokens: one connection
        await asyncio.sleep(0)
        assert len(rec.conns) == 1 and started == [["1", "2", "3", "4"]]
        await rec.refresh(dict(games, **g3))      # a kick-off: the first is full, so a second opens
        await asyncio.sleep(0)
        assert len(rec.conns) == 2 and started[1] == ["5", "6"]
        rec.listed["g:2"] = (time.time() - grr.LISTING_GRACE_S - 1, games["g:2"])
        await rec.refresh({"g:1": games["g:1"], **g3})   # g:2 left the listing more than the grace ago
        assert rec.conns[0].games.keys() == {"g:1"}
        assert rec.conns[0].ws.sent == [{"assets_ids": ["3", "4"], "operation": "unsubscribe"}]
        g4 = {"g:4": [{"tok0": "7", "tok1": "8", "cid": "0x7", "game": "g:4"}]}
        await rec.refresh({"g:1": games["g:1"], **g3, **g4})   # room again on the first: no new socket
        assert len(rec.conns) == 2 and rec.conns[0].games.keys() == {"g:1", "g:4"}
        assert rec.conns[0].ws.sent[-1] == {"assets_ids": ["7", "8"], "operation": "subscribe"}
        assert set(rec.tape.index) >= {"1", "2", "3", "4", "5", "6", "7", "8"}
        for c in rec.conns:
            c.close()
        await asyncio.gather(*(c.task for c in rec.conns), return_exceptions=True)
        rec.tape.close()

    asyncio.run(go())


def test_one_listing_that_misses_a_game_does_not_drop_it(tmp_path):
    rec = grr.Recorder(str(tmp_path))
    games = {"g:1": toks(1, "a"), "g:2": toks(1, "b")}
    assert set(rec.merged(games, 1_000.0)) == {"g:1", "g:2"}
    assert set(rec.merged({"g:1": games["g:1"]}, 1_060.0)) == {"g:1", "g:2"}
    assert set(rec.merged({"g:1": games["g:1"]}, 1_000.0 + grr.LISTING_GRACE_S + 1)) == {"g:1"}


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
    new, gone = grr.plan(games, {"g:1"}, {}, now, seen, ko, sports_since=0.0)
    assert new == ["g:2"] and gone == ["g:1"]
    # the feed came up late: it has not watched long enough to say
    new, gone = grr.plan(games, set(), {}, now, seen, ko, sports_since=now - 60)
    assert new == ["g:2", "g:1", "g:3"] and gone == []          # the one the feed spoke of first
    # never connected: nothing is dropped for coverage
    new, _ = grr.plan(games, set(), {}, now, seen, ko, sports_since=None)
    assert len(new) == 3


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



def test_only_the_totals_lines_a_goal_soon_decides_are_kept():
    more = {"gameId": 8, "title": "A vs. B - More Markets", "slug": "epl-a-b-2026-11-28-more-markets",
            "volume": 1234.5, "markets": [market("totals", "21", "22", line=2.5, outs=["Over", "Under"]),
                                         market("totals", "23", "24", line=3.5, outs=["Over", "Under"]),
                                         market("soccer_first_to_score", "25", "26"),
                                         market("first_half_totals", "27", "28", line=0.5)]}
    games, teams = {}, {}
    grr.parse_events([more], games, teams)
    assert [(m["fam"], m["tok0"]) for m in games["g:8"]] == [("totals", "21"), ("soccer_first_to_score", "25")]
    assert games["g:8"][0]["league"] == "epl" and games["g:8"][0]["vol"] == 1234.5


def lg_game(league, vol=0.0):
    return [{"tok0": f"{league}{vol}a", "tok1": f"{league}{vol}b", "league": league, "vol": vol}]


def test_leagues_the_feed_never_covers_are_skipped_and_the_cap_ranks_the_rest():
    games = {"g:1": lg_game("epl", 10.0), "g:2": lg_game("bel1", 99.0), "g:3": lg_game("xyz", 50.0),
             "g:4": lg_game("lal", 5.0), "g:5": lg_game("bel1", 1.0)}
    cover = {"epl": True, "lal": True, "bel1": False}
    new, gone = grr.plan(games, set(), {}, 0.0, seen={"g:5": 1.0}, cover=cover, max_games=10)
    assert new == ["g:1", "g:4", "g:5", "g:3"]      # covered (and heard) by volume, then unknown; bel1 g:2 skipped
    new, _ = grr.plan(games, {"g:1"}, {}, 0.0, cover=cover, max_games=2)
    assert new == ["g:4"]                            # one place left; the followed game keeps its place
    _, gone = grr.plan(games, {"g:2"}, {}, 0.0, cover=cover, max_games=2)
    assert gone == ["g:2"]


def test_the_recorder_learns_which_leagues_the_feed_covers(tmp_path):
    async def go():
        rec = grr.Recorder(str(tmp_path))
        rec.cover = {}
        rec.sports_since = 0.0
        ko = "2026-11-27 10:00:00+00"
        games = {f"g:{k}": [{"tok0": f"{k}a", "tok1": f"{k}b", "cid": "0x", "game": f"g:{k}", "ko": ko,
                             "league": "xyz" if k < 3 else "abc"}] for k in range(1, 5)}
        rec.games = games
        rec.on_sports({"gameId": 3, "score": "0-0", "live": True, "period": "1H"}, 1_000)
        assert rec.cover == {"abc": True}
        c = grr.Conn(rec)
        c.games = {g: [m["tok0"], m["tok1"]] for g, ms in games.items() for m in ms}
        rec.conns = [c]
        await rec.refresh(games)                       # well past kick-off: g:1, g:2, g:4 never heard of
        assert rec.cover["xyz"] is False and rec.cover["abc"] is True
        assert set(c.games) == {"g:3"}
        rec.tape.close()
    asyncio.run(go())
