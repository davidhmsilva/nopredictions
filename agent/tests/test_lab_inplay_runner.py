"""Lab live rules: every way a live trade could stop being the rule that was saved."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import lab_inplay_runner as lr  # noqa: E402

T0 = datetime(2026, 9, 29, 19, 0, tzinfo=timezone.utc)


def _ko(home_p, away_p):
    return {"legs": {"FC Porto": {"price": home_p, "token_id": "h"},
                     "CD Tondela": {"price": away_p, "token_id": "a"}}}


def _spec(**kw):
    base = {"kind": "inplay", "market": "win", "team": "favourite", "ko_odds_min": None, "ko_odds_max": None,
            "minute_min": 5, "minute_max": 85, "score": "any", "pressure": "none",
            "pressure_level": "pressing", "pressure_window": "match", "odds_min": None, "odds_max": None,
            "exit": "hold", "exit_goal": "any", "exit_wait_min": 5, "exit_minute": None, "leagues": None}
    base.update(kw)
    return base


def test_the_team_follows_the_kickoff_price_and_api_football_names():
    assert lr.team_side(_spec(team="favourite"), _ko(0.72, 0.10), "FC Porto", "Tondela") == ("home", 0.72)
    # api-football lists them the other way round: the side follows the NAME
    assert lr.team_side(_spec(team="favourite"), _ko(0.72, 0.10), "Tondela", "FC Porto") == ("away", 0.72)
    assert lr.team_side(_spec(team="underdog"), _ko(0.72, 0.10), "FC Porto", "Tondela") == ("away", 0.10)
    assert lr.team_side(_spec(team="home"), None, "FC Porto", "Tondela") == ("home", None)
    # favourite with no kick-off price is unknown, never guessed
    assert lr.team_side(_spec(team="favourite"), None, "FC Porto", "Tondela") == (None, None)
    assert lr.team_side(_spec(team="favourite"), _ko(0.72, 0.10), "FC Porto", "Benfica") == (None, None)


def test_score_states_are_relative_to_the_team():
    assert lr.score_ok("level", None, 1, 1) and not lr.score_ok("level", None, 1, 0)
    assert lr.score_ok("goalless", None, 0, 0) and not lr.score_ok("goalless", None, 1, 1)
    assert lr.score_ok("team_ahead", "away", 0, 1) and not lr.score_ok("team_ahead", "home", 0, 1)
    assert lr.score_ok("team_behind", "home", 0, 1)
    assert not lr.score_ok("team_ahead", None, 0, 1)


def test_pressure_gates():
    press = _spec(pressure="team")
    assert lr.pressure_ok(press, "home", (25.0, 4.0))
    assert not lr.pressure_ok(press, "home", (25.0, 10.0))       # pressing, not out-pressing
    assert not lr.pressure_ok(press, "away", (25.0, 4.0))
    assert lr.pressure_ok(_spec(pressure="either"), None, (4.0, 25.0))
    assert lr.pressure_ok(_spec(pressure="match"), None, (20.0, 20.0))
    assert not lr.pressure_ok(_spec(pressure="match", pressure_level="dominating"), None, (20.0, 20.0))
    assert not lr.pressure_ok(press, "home", None)                 # no reading, no entry
    assert lr.pressure_ok(_spec(), None, None)


def test_odds_bands_are_decimal_odds_on_a_probability():
    assert lr.odds_in(1.30, 1.50, 0.72)          # 1.39
    assert not lr.odds_in(1.30, 1.50, 0.80)      # 1.25
    assert lr.odds_in(None, None, None)
    assert not lr.odds_in(1.3, None, None)


def _pos(spec, h=0, a=0, side="home"):
    return {"spec": spec, "status": "open", "entry_home_goals": h, "entry_away_goals": a,
            "team_side": side, "goals_reversed": 0, "goal_seen_at": None, "goal_minute": None,
            "goal_home_goals": None, "goal_away_goals": None}


def test_after_any_goal_waits_and_a_disallowed_goal_cancels():
    p = _pos(_spec(exit="after_goal", exit_wait_min=3))
    assert lr.step(p, 1, 0, 30, T0) == "goal"
    assert lr.step(p, 0, 0, 31, T0 + timedelta(minutes=1)) == "reversed"
    assert lr.step(p, 0, 1, 40, T0 + timedelta(minutes=10)) == "goal"
    assert lr.step(p, 0, 1, 43, T0 + timedelta(minutes=13)) == "sell_due"


def test_after_the_teams_goal_ignores_the_opponents():
    p = _pos(_spec(exit="after_goal", exit_goal="team"), side="away")
    assert lr.step(p, 1, 0, 30, T0) == "hold"                       # home scored: not ours
    assert lr.step(p, 1, 1, 35, T0 + timedelta(minutes=5)) == "goal"  # the away team did
    assert lr.step(p, 1, 1, 40, T0 + timedelta(minutes=10)) == "sell_due"
    q = _pos(_spec(exit="after_goal", exit_goal="opponent"), side="home")
    assert lr.step(q, 1, 0, 30, T0) == "hold"
    assert lr.step(q, 1, 1, 31, T0) == "goal"


def test_at_minute_and_hold():
    p = _pos(_spec(exit="at_minute", exit_minute=80))
    assert lr.step(p, 0, 0, 79, T0) == "hold"
    assert lr.step(p, 0, 0, 80, T0) == "sell_due" and p["goal_seen_at"] == T0
    h = _pos(_spec(exit="hold"))
    assert lr.step(h, 3, 3, 89, T0) == "hold"


def _sides(yes, no, team=None):
    long = {"description": yes, "long": True, "price": "0.50", "quote": {"value": "0.51"}}
    short = {"description": no, "long": False, "price": "0.51", "quote": {"value": "0.50"}}
    if team:
        long["team"] = short["team"] = {"name": team}
    return [short, long]


def _mkt(kind, slug, q, sides):
    return {"sportsMarketType": kind, "slug": slug, "question": q, "marketSides": sides, "active": True}


W, TOT = "soccer_team_full_time_winner", "soccer_team_full_game_total"
FX = {"title": "FC Porto vs. CD Tondela", "slug": "ligpor-fcp-ton-2026-09-29", "markets": [
    _mkt(W, "atc-ligpor-fcp-ton-2026-09-29-fcp", "Will FC Porto win?", _sides("Yes", "No", "FC Porto")),
    _mkt(W, "atc-ligpor-fcp-ton-2026-09-29-ton", "Will CD Tondela win?", _sides("Yes", "No", "CD Tondela")),
    _mkt(W, "atc-ligpor-fcp-ton-2026-09-29-draw", "Will it end in a draw?", _sides("Yes", "No")),
    _mkt("soccer_team_first_half_winner", "atc-ligpor-fcp-ton-2026-09-29-fh-draw",
         "Will the first half end in a draw?", _sides("Yes", "No")),
    _mkt(TOT, "tsc-ligpor-fcp-ton-2026-09-29-1pt5", "More than 1.5?", _sides("Over", "Under")),
]}


def test_the_market_bought_is_the_one_named():
    win = lr.market_token(_spec(market="win"), FX, "away", "FC Porto", "Tondela", 0)
    assert (win["slug"], win["side"]) == ("atc-ligpor-fcp-ton-2026-09-29-ton", "long")
    draw = lr.market_token(_spec(market="draw"), FX, None, "FC Porto", "Tondela", 0)
    assert draw["slug"] == "atc-ligpor-fcp-ton-2026-09-29-draw"       # never the first-half one
    ng = lr.market_token(_spec(market="next_goal"), FX, None, "FC Porto", "Tondela", 1)
    assert (ng["slug"], ng["side"], ng["target_line"]) == ("tsc-ligpor-fcp-ton-2026-09-29-1pt5", "long", 1.5)
    assert lr.market_token(_spec(market="next_goal"), FX, None, "FC Porto", "Tondela", 3) is None


def test_kickoff_prices_are_the_last_read_before_the_whistle():
    ko = datetime(2026, 9, 29, 19, tzinfo=timezone.utc)
    state = lr.UsKickoff()
    state.capture([dict(FX, kickoff=ko)], now=ko - timedelta(minutes=5))
    legs = state.ko["FC Porto vs. CD Tondela"]["legs"]
    assert set(legs) == {"FC Porto", "CD Tondela"} and legs["FC Porto"]["price"] == 0.505
    # After kick-off a fresh read is not "at kick-off": the last one stands.
    moved = dict(FX, kickoff=ko, markets=[])
    state.capture([moved], now=ko + timedelta(minutes=1))
    assert state.get(moved)["legs"]["FC Porto"]["price"] == 0.505


def test_a_position_sells_into_the_book_of_its_own_venue(monkeypatch):
    seen = []
    monkeypatch.setattr(lr.pm_us, "book", lambda slug, side: seen.append(("us", slug, side)) or {})
    monkeypatch.setattr(lr, "_fetch_book", lambda tok: seen.append(("com", tok["token_id"])) or {})
    lr.position_book({"venue": "polymarket_us", "market_slug": "tsc-x-1pt5", "side": "long"})
    lr.position_book({"venue": "polymarket", "token_id": "123"})
    lr.position_book({"token_id": "456"})                          # rows from before db/092
    assert seen == [("us", "tsc-x-1pt5", "long"), ("com", "123"), ("com", "456")]


def _sig(**kw):
    base = dict(minute=30, home="FC Porto", away="Tondela", home_goals=0, away_goals=0, has_stats=False)
    base.update(kw)
    return SimpleNamespace(**base)


def test_pre_book_checks_minute_league_ko_band():
    ok, side, ko, _ = lr.pre_book_checks(_spec(ko_odds_min=1.3, ko_odds_max=1.5), _sig(), FX, _ko(0.72, 0.1), "POR-PL")
    assert ok and side == "home" and ko == 0.72
    assert not lr.pre_book_checks(_spec(minute_min=40), _sig(), FX, _ko(0.72, 0.1), "POR-PL")[0]
    assert not lr.pre_book_checks(_spec(leagues=["ITA-SA"]), _sig(), FX, _ko(0.72, 0.1), "POR-PL")[0]
    assert not lr.pre_book_checks(_spec(ko_odds_min=1.5, ko_odds_max=1.8), _sig(), FX, _ko(0.72, 0.1), "POR-PL")[0]
    # a pressure rule on a match with no stats never fires
    assert not lr.pre_book_checks(_spec(pressure="team"), _sig(), FX, _ko(0.72, 0.1), "POR-PL")[0]
