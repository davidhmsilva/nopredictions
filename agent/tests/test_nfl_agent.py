"""The parts of nfl_agent that invert a bet when they are wrong: which team a
token pays on, which line it is, the de-vig, and the EV after the fee."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import nfl_agent as na  # noqa: E402
import nfl_model as nm  # noqa: E402

KO = datetime.now(timezone.utc) + timedelta(hours=2)


def _mkt(fam, q, outs, bid, ask, line=None, liq=50_000):
    return {"sportsMarketType": fam, "question": q, "outcomes": json.dumps(outs),
            "clobTokenIds": json.dumps([f"{q}|0", f"{q}|1"]), "bestBid": bid, "bestAsk": ask,
            "liquidityNum": liq, "line": line, "conditionId": f"c-{q}", "active": True,
            "closed": False, "acceptingOrders": True}


def _event(markets, home_first=False):
    teams = [{"name": "Washington Commanders", "alias": "Commanders", "abbreviation": "was",
              "ordering": "away"},
             {"name": "Philadelphia Eagles", "alias": "Eagles", "abbreviation": "phi",
              "ordering": "home"}]
    if home_first:
        teams.reverse()
    return {"slug": "nfl-was-phi-2026-09-13", "title": "Commanders vs. Eagles",
            "startTime": KO.isoformat(), "teams": teams, "markets": markets}


def _sharp(ml_home=0.70, spread_pt=-6.0, total=(44.5, 0.49)):
    home, away = "Philadelphia Eagles", "Washington Commanders"
    a = nm.anchor(give_a=-spread_pt, p_cover_a=0.5, p_win_a=ml_home,
                  total_line=total[0], p_over=total[1])
    return na.Sharp("pinnacle", a, {home: (ml_home, ml_home), away: (1 - ml_home, 1 - ml_home)},
                    {home: (spread_pt, 0.5, 0.5), away: (-spread_pt, 0.5, 0.5)},
                    (total[0], (total[1], total[1]), (1 - total[1], 1 - total[1])), True,
                    datetime.now(timezone.utc))


def test_game_uses_pm_home_designation_not_title_order():
    g = na.game_from_event(_event([], home_first=True))
    assert g.home == "Philadelphia Eagles" and g.away == "Washington Commanders"
    assert g.team("Eagles") == "Philadelphia Eagles" and g.team("was") == "Washington Commanders"


def test_non_game_slugs_are_ignored():
    ev = _event([])
    ev["slug"] = "nfl-was-phi-2026-09-13-player-props"
    assert na.game_from_event(ev) is None


def test_spread_tokens_map_to_the_named_team_and_its_opponent():
    g = na.game_from_event(_event([_mkt("spreads", "Spread: Eagles (-4.5)",
                                        ["Eagles", "Commanders"], 0.55, 0.56, line=-4.5)]))
    cs = {c.side: c for c in na.candidates(g, _sharp())}
    eagles, wash = cs["Philadelphia Eagles"], cs["Washington Commanders"]
    assert eagles.line == -4.5 and wash.line == 4.5
    assert eagles.ask == pytest.approx(0.56) and wash.ask == pytest.approx(0.45)
    # Eagles expected to win by ~6-7: laying 4.5 is better than even
    assert eagles.fair_raw > 0.5 > wash.fair_raw
    assert eagles.fair_raw + wash.fair_raw == pytest.approx(1.0)


def test_spread_with_line_field_disagreeing_with_question_is_dropped():
    g = na.game_from_event(_event([_mkt("spreads", "Spread: Eagles (-4.5)",
                                        ["Eagles", "Commanders"], 0.55, 0.56, line=-3.5)]))
    assert na.candidates(g, _sharp()) == []


def test_spread_whose_first_outcome_is_not_the_named_team_is_dropped():
    g = na.game_from_event(_event([_mkt("spreads", "Spread: Eagles (-4.5)",
                                        ["Commanders", "Eagles"], 0.55, 0.56, line=-4.5)]))
    assert na.candidates(g, _sharp()) == []


def test_exact_half_point_line_uses_the_book_price_not_the_model():
    g = na.game_from_event(_event([_mkt("totals", "Commanders vs. Eagles: O/U 44.5",
                                        ["Over", "Under"], 0.47, 0.48, line=44.5)]))
    cs = {c.side: c for c in na.candidates(g, _sharp(total=(44.5, 0.49)))}
    assert cs["Over"].source == "sharp_exact" and cs["Over"].fair == pytest.approx(0.49)
    assert cs["Under"].fair == pytest.approx(0.51)


def test_model_lines_carry_a_haircut_growing_with_distance():
    g = na.game_from_event(_event([
        _mkt("totals", "Commanders vs. Eagles: O/U 45.5", ["Over", "Under"], 0.44, 0.45, line=45.5),
        _mkt("totals", "Commanders vs. Eagles: O/U 51.5", ["Over", "Under"], 0.29, 0.30, line=51.5)]))
    cs = {(c.side, c.line): c for c in na.candidates(g, _sharp())}
    near, far = cs[("Over", 45.5)], cs[("Over", 51.5)]
    assert near.source == far.source == "sharp_model"
    assert (far.fair_raw - far.fair) > (near.fair_raw - near.fair) > 0


def test_quarter_and_team_totals_are_never_priced():
    g = na.game_from_event(_event([
        _mkt("totals", "Commanders vs. Eagles: 1H O/U 22.5", ["Over", "Under"], 0.49, 0.50, line=22.5),
        _mkt("team_totals", "Eagles Team Total: O/U 24.5", ["Over", "Under"], 0.50, 0.51, line=24.5),
        _mkt("q1_spreads", "1Q Spread: Eagles (-0.5)", ["Eagles", "Commanders"], 0.49, 0.50, line=-0.5)]))
    assert na.candidates(g, _sharp()) == []


def test_wide_or_thin_books_are_gated():
    g = na.game_from_event(_event([
        _mkt("moneyline", "Commanders vs. Eagles", ["Commanders", "Eagles"], 0.25, 0.31),
        _mkt("totals", "Commanders vs. Eagles: O/U 44.5", ["Over", "Under"], 0.47, 0.48,
             line=44.5, liq=500)]))
    assert na.candidates(g, _sharp()) == []


def test_moneyline_needs_both_teams_resolved():
    g = na.game_from_event(_event([_mkt("moneyline", "Commanders vs. Eagles",
                                        ["Commanders", "Giants"], 0.30, 0.31)]))
    assert na.candidates(g, _sharp()) == []


def test_devig_both_methods_sum_to_one_and_agree_on_even_prices():
    (p1, p2), (w1, w2) = na.devig(1.95, 1.95)
    assert p1 == pytest.approx(0.5) and w1 == pytest.approx(0.5)
    (p1, p2), (w1, w2) = na.devig(1.38, 3.27)
    assert p1 + p2 == pytest.approx(1) and w1 + w2 == pytest.approx(1, abs=1e-6)
    assert w1 > p1          # power gives the favourite more than proportional


def test_ev_includes_the_taker_fee():
    # fair == ask loses exactly the fee
    assert na.ev_pct(0.5, 0.5) == pytest.approx(100 * (1 / 1.025 - 1))
    assert na.ev_pct(0.52, 0.50) > 0 > na.ev_pct(0.505, 0.50)


def test_model_anchor_reproduces_the_book():
    a = nm.anchor(give_a=6.0, p_cover_a=0.505, p_win_a=0.703, total_line=44.5, p_over=0.49)
    assert abs(a.ml_resid_pp) < 0.5
    assert nm.win_prob(a.mu, a.sigma) == pytest.approx(0.703, abs=0.005)
    assert nm.over_prob(a.T, 44.5) == pytest.approx(0.49, abs=0.002)


def test_key_numbers_make_3_worth_more_than_4():
    # at a pick'em, moving from +2.5 to +3.5 buys far more than +3.5 to +4.5
    v = lambda give: nm.cover_prob(0.0, give)              # noqa: E731
    assert (v(-3.5) - v(-2.5)) > 2 * (v(-4.5) - v(-3.5))


# ── provisional grading from the final score (db/056) ────────────────────────
#
# These are the real 2026-09-20 games that sat OPEN for hours while Polymarket
# had not resolved. A side error here inverts the bet, so every branch is
# pinned, including the two games the 3h clock wrongly called finished.

CAR_ATL = ("Atlanta Falcons", "Carolina Panthers", 3, 34)      # home, away, home_sc, away_sc


@pytest.mark.parametrize("mt,line,side,home,away,hs,as_,want", [
    # totals — the line is never an integer, so no push
    ("totals", 40.5, "Under", "Chicago Bears", "Minnesota Vikings", 3, 9, "won"),
    ("totals", 39.5, "Under", "Baltimore Ravens", "New Orleans Saints", 17, 24, "lost"),
    ("totals", 46.5, "Under", "Tennessee Titans", "Philadelphia Eagles", 20, 24, "won"),
    ("totals", 52.5, "Under", "New England Patriots", "Pittsburgh Steelers", 20, 3, "won"),
    ("totals", 40.5, "Over", "Chicago Bears", "Minnesota Vikings", 3, 9, "lost"),
    # spreads — `line` is signed from the BOUGHT team's side
    ("spreads", 6.5, "Atlanta Falcons", *CAR_ATL, "lost"),        # lost by 31, +6.5
    ("spreads", 6.5, "Houston Texans", "Houston Texans", "Cincinnati Bengals", 6, 20, "lost"),
    ("spreads", 6.5, "New York Giants", "New York Giants", "Dallas Cowboys", 20, 17, "won"),
    ("spreads", -7.5, "Detroit Lions", "Detroit Lions", "New Orleans Saints", 20, 10, "won"),
    ("spreads", -7.5, "Detroit Lions", "Detroit Lions", "New Orleans Saints", 20, 14, "lost"),
    # the away side of a spread is graded from its own score, not the home one
    ("spreads", 6.5, "Carolina Panthers", *CAR_ATL, "won"),
    # moneyline
    ("moneyline", None, "Tampa Bay Buccaneers", "Tampa Bay Buccaneers", "Cleveland Browns", 19, 23, "lost"),
    ("moneyline", None, "Cleveland Browns", "Tampa Bay Buccaneers", "Cleveland Browns", 19, 23, "won"),
])
def test_grade_scores_the_side_that_was_bought(mt, line, side, home, away, hs, as_, want):
    got = na.grade(mt, line, side, home, away, hs, as_)
    assert got is not None and got[0] == want


def test_grade_pushes_are_void_never_a_win():
    # Polymarket quotes half-points, so a push needs a whole-number line — it
    # still has to come back void rather than fall through to "won".
    assert na.grade("spreads", -7, "A Team", "A Team", "B Team", 21, 14)[0] == "void"
    assert na.grade("moneyline", None, "A Team", "A Team", "B Team", 17, 17)[0] == "void"


def test_grade_fails_closed_on_a_side_it_cannot_place():
    # a side naming neither team must never be graded — it would invert the bet
    assert na.grade("spreads", 6.5, "Seattle Seahawks", "Atlanta Falcons", "Carolina Panthers", 3, 34) is None
    assert na.grade("moneyline", None, "Nobody FC", "A Team", "B Team", 1, 0) is None
    assert na.grade("totals", None, "Under", "A Team", "B Team", 10, 10) is None
    assert na.grade("totals", 40.5, "Nonsense", "A Team", "B Team", 10, 10) is None
    assert na.grade("first_half_totals", 20.5, "Over", "A Team", "B Team", 10, 10) is None


def test_grade_matches_team_names_case_and_punctuation_insensitively():
    assert na.grade("moneyline", None, "san francisco 49ers",
                    "San Francisco 49ers", "Miami Dolphins", 24, 17)[0] == "won"


def test_espn_finals_keeps_only_finished_games(monkeypatch):
    payload = {"events": [
        {"competitions": [{"status": {"type": {"name": "STATUS_FINAL"}}, "competitors": [
            {"homeAway": "home", "team": {"displayName": "Chicago Bears"}, "score": "3"},
            {"homeAway": "away", "team": {"displayName": "Minnesota Vikings"}, "score": "9"}]}]},
        # heading to overtime — the 3h clock had already passed on this one
        {"competitions": [{"status": {"type": {"name": "STATUS_END_PERIOD"}}, "competitors": [
            {"homeAway": "home", "team": {"displayName": "New York Jets"}, "score": "17"},
            {"homeAway": "away", "team": {"displayName": "Green Bay Packers"}, "score": "17"}]}]},
        # suspended
        {"competitions": [{"status": {"type": {"name": "STATUS_DELAYED"}}, "competitors": [
            {"homeAway": "home", "team": {"displayName": "Tampa Bay Buccaneers"}, "score": "19"},
            {"homeAway": "away", "team": {"displayName": "Cleveland Browns"}, "score": "23"}]}]},
    ]}

    class R:
        @staticmethod
        def json():
            return payload
    monkeypatch.setattr(na.requests, "get", lambda *a, **k: R())
    finals = na._espn_finals()
    assert finals == {(na._norm("Chicago Bears"), na._norm("Minnesota Vikings")): (3, 9)}


def test_espn_finals_is_empty_when_espn_is_down(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no network")
    monkeypatch.setattr(na.requests, "get", boom)
    assert na._espn_finals() == {}


# ── obs_version 2: no bet is priced off an old line ──────────────────────────

def _dk_block(home_ml="-230", away_ml="+190"):
    c = lambda **k: {"close": k, "open": {"odds": "-999", "line": "-99"}}          # noqa: E731
    return [{"provider": {"name": "DraftKings"},
             "moneyline": {"home": c(odds=home_ml), "away": c(odds=away_ml)},
             "pointSpread": {"home": c(line="-5.5", odds="-110"), "away": c(line="+5.5", odds="-110")},
             "total": {"over": c(line="o44.5", odds="-105"), "under": c(line="u44.5", odds="-115")}}]


def _dk_cache(now, odds=None):
    mk = na.dk_markets(odds or _dk_block(), "Philadelphia Eagles", "Washington Commanders")
    return {"fetched_at_dt": now, "data": [{
        "home_team": "Philadelphia Eagles", "away_team": "Washington Commanders",
        "commence_time": KO.isoformat(), "bookmakers": [{"key": na.DK_BOOK, "markets": mk}]}]}


@pytest.mark.parametrize("raw,dec", [("+150", 2.5), ("-200", 1.5), ("EVEN", 2.0), ("-100", 2.0),
                                     (None, None), ("OFF", None), ("50", None)])
def test_american_odds(raw, dec):
    got = na.american_to_decimal(raw)
    assert got is None if dec is None else got == pytest.approx(dec)


def test_dk_markets_reads_the_current_line_and_drops_half_a_market():
    mk = {m["key"]: m["outcomes"] for m in na.dk_markets(_dk_block(), "H", "A")}
    assert [(o["name"], o["point"]) for o in mk["spreads"]] == [("H", -5.5), ("A", 5.5)]
    assert [(o["name"], o["point"]) for o in mk["totals"]] == [("Over", 44.5), ("Under", 44.5)]
    broken = _dk_block(away_ml="OFF")
    broken[0]["pointSpread"]["away"]["close"]["line"] = "+6.5"
    assert [m["key"] for m in na.dk_markets(broken, "H", "A")] == ["totals"]
    assert na.dk_markets([{"provider": {"name": "ESPN BET"}}], "H", "A") is None
    assert na.dk_markets(None, "H", "A") is None


def test_a_draftkings_price_never_reads_as_a_pinnacle_one():
    g = na.game_from_event(_event([
        _mkt("moneyline", "Commanders vs. Eagles", ["Commanders", "Eagles"], 0.32, 0.33),
        _mkt("spreads", "Spread: Eagles (-4.5)", ["Eagles", "Commanders"], 0.55, 0.56, line=-4.5)]))
    sh = na.sharp_for(g, _dk_cache(datetime.now(timezone.utc)))
    assert sh.book == na.DK_SHARP and sh.ml["Philadelphia Eagles"][0] > 0.6
    assert {c.source for c in na.candidates(g, sh)} == {"dk_exact", "dk_model"}


def test_an_old_line_is_never_picked():
    pin, dk = _sharp(), object()
    assert na.pick_line(pin, 10, 20, dk) == (pin, True)
    assert na.pick_line(pin, 26, 20, dk) == (dk, False)
    assert na.pick_line(pin, 2850, 20, None) == (None, False)
    assert na.pick_line(None, None, 20, dk) == (dk, False)


def test_a_bet_due_outranks_a_close_due():
    now = datetime.now(timezone.utc)
    mk = lambda slug, m: na.Game(**{**na.game_from_event(_event([])).__dict__, "slug": slug,   # noqa: E731
                                    "kickoff": now + timedelta(minutes=m)})
    old = {"fetched_at_dt": now - timedelta(hours=5)}
    bets = {"a": {"closing_price": None}}
    assert na._odds_needed([mk("a", 5)], bets, old, now) == "close"
    assert na._odds_needed([mk("a", 5), mk("b", 30)], bets, old, now) == "force"
    assert na._odds_needed([mk("b", 600)], {}, old, now) == "edge"


@pytest.mark.parametrize("mins,dk,source", [(30, True, "dk"), (30, False, "pm_mid"), (300, True, None)])
def test_run_with_a_two_day_old_snapshot(monkeypatch, mins, dk, source):
    """The 2026-12 failure end to end: credits gone, the last snapshot days old."""
    now = datetime.now(timezone.utc)
    ev = _event([_mkt("moneyline", "Commanders vs. Eagles", ["Commanders", "Eagles"], 0.32, 0.33)])
    g = na.Game(**{**na.game_from_event(ev).__dict__, "kickoff": now + timedelta(minutes=mins)})
    stale = _dk_cache(now - timedelta(hours=48), _dk_block("+300", "-400"))     # the favourite flipped since
    stale["data"][0]["bookmakers"][0]["key"] = "pinnacle"
    stale["remaining"] = 0
    fresh = _dk_cache(now)
    for c in (stale, fresh):
        c["data"][0]["commence_time"] = g.kickoff.isoformat()
    placed = []

    class Conn:
        def cursor(self, **k): return self
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, *a): pass
        def fetchone(self): return (20,)
    monkeypatch.setattr(na, "fetch_pm_games", lambda _n: [g])
    monkeypatch.setattr(na, "_conn", Conn)
    monkeypatch.setattr(na, "ensure_strategy", lambda c: 20)
    monkeypatch.setattr(na, "bet_games", lambda *a: {})
    monkeypatch.setattr(na, "last_snapshot_written", lambda *a: {})
    monkeypatch.setattr(na, "write_candidates", lambda *a, **k: None)
    monkeypatch.setattr(na, "load_cache", lambda: stale)
    monkeypatch.setattr(na, "fetch_odds", lambda: None)
    monkeypatch.setattr(na, "fetch_dk", lambda games, n: fresh if dk else None)
    monkeypatch.setattr(na, "fetch_book", lambda t: {"bid": 0.32, "ask": 0.33, "ask_depth_usd": 9e3}
                        if t.endswith("|0") else {"bid": 0.67, "ask": 0.68, "ask_depth_usd": 9e3})
    monkeypatch.setattr(na, "write_trade", lambda c, s, gm, sh, cand, kind, st, n:
                        placed.append((kind, cand.source, sh.snapshot_at if sh else None)) or 1)
    na.run_once()
    if source is None:
        assert placed == []                       # hours out: wait for a real line
    else:
        (kind, src, snap), = placed
        assert kind == "forced" and src.startswith(source) and snap in (None, now)
