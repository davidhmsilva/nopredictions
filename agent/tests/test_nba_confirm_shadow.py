"""What would make the shadow arm lie: judging too early, on an old line or by
another rule than the agent's; betting a game twice; and, above all, any way for
it to touch the agent's bets, its record or its Odds API credits."""
import ast
import functools
import json
import os
import random
import re
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import nba_agent as na  # noqa: E402
import nba_confirm_shadow as sh  # noqa: E402
import nba_maker  # noqa: E402
import nba_model as nm  # noqa: E402

NOW = datetime(2027, 1, 5, 18, 0, tzinfo=timezone.utc)
NETS, PISTONS = "Brooklyn Nets", "Detroit Pistons"
SOURCE = open(sh.__file__).read()


def _mkt(q, bid, ask, line, fam="totals", outs=("Over", "Under"), liq=50_000):
    return {"sportsMarketType": fam, "question": q, "outcomes": json.dumps(list(outs)),
            "clobTokenIds": json.dumps([f"{q}|0", f"{q}|1"]), "bestBid": bid, "bestAsk": ask,
            "liquidityNum": liq, "line": line, "conditionId": f"c-{q}", "active": True,
            "closed": False, "acceptingOrders": True}


def _game(markets, ko=NOW + timedelta(hours=8)):
    g = na.game_from_event({
        "slug": "nba-det-bkn-2027-01-05", "title": "Pistons vs. Nets", "startTime": ko.isoformat(),
        "teams": [{"name": "Pistons", "alias": "Pistons", "abbreviation": "det", "ordering": "away"},
                  {"name": "Nets", "alias": "Nets", "abbreviation": "bkn", "ordering": "home"}],
        "markets": markets})
    assert g is not None
    return g


@functools.lru_cache(maxsize=None)
def _anchor(p_over, total):                               # solving one takes a quarter of a second
    return nm.anchor(give_a=-6.5, p_cover_a=0.5, p_win_a=0.30, total_line=total, p_over=p_over)


def _sharp(p_over=0.52, total=221.5, book=na.DK_SHARP, at=NOW):
    a = _anchor(p_over, total)
    return na.Sharp(book, a, {NETS: (0.30, 0.30), PISTONS: (0.70, 0.70)},
                    {NETS: (6.5, 0.5, 0.5), PISTONS: (-6.5, 0.5, 0.5)},
                    (total, (p_over, p_over), (1 - p_over, 1 - p_over)), True, at)


Q = "Pistons vs. Nets: O/U 221.5"
OVER = f"{Q}|0"


def _bet(minutes_ago, ask=0.47, **kw):
    return {"paper_trade_id": 9001, "market_type": "totals", "line": 221.5, "side": "Over",
            "condition_id": f"c-{Q}", "token_id": OVER, "signal_at": NOW - timedelta(minutes=minutes_ago),
            "signal_ask": ask, "signal_fair": 0.52, "signal_fair_raw": 0.52, "signal_source": "dk_exact",
            "signal_ev": 7.6, **kw}


def _sig(seq, status, minutes_ago, token=OVER):
    return {"id": seq, "seq": seq, "status": status, "token_id": token,
            "signal_at": NOW - timedelta(minutes=minutes_ago)}


@pytest.fixture
def books(monkeypatch):
    """The CLOB: {token: (bid, ask, depth)}; a token not in it does not answer."""
    b: dict = {}

    def fetch(tok):
        if tok not in b:
            return None
        bid, ask, depth = b[tok]
        return {"bid": bid, "ask": ask, "ask_depth_usd": depth}
    monkeypatch.setattr(na, "fetch_book", fetch)
    return b


# ── when it judges, and by which rule ────────────────────────────────────────

def _step(g, bet, sigs, s, fresh=True, now=NOW):
    return sh.step(g, bet, sigs, s, fresh, now)


def test_nothing_is_decided_before_thirty_minutes(books):
    books[OVER] = (0.46, 0.47, 500)
    g = _game([_mkt(Q, 0.46, 0.47, 221.5)])
    p = _step(g, _bet(29.9), [], _sharp())
    assert [s["seq"] for s in p.new] == [1] and p.new[0]["source"] == "agent"
    assert p.decided == [] and len(p.readings) == 1


def test_an_edge_still_there_is_confirmed_at_the_price_of_now(books):
    books[OVER] = (0.47, 0.48, 500)                       # a cent dearer than the agent paid
    g = _game([_mkt(Q, 0.46, 0.47, 221.5)])
    p = _step(g, _bet(31), [_sig(1, "waiting", 31)], _sharp())
    ((seq, status, _why, c),) = p.decided
    assert (seq, status) == (1, "confirmed") and c.ask == 0.48
    assert p.new == []


def test_an_edge_that_left_is_gone(books):
    books[OVER] = (0.46, 0.47, 500)
    g = _game([_mkt(Q, 0.46, 0.47, 221.5)])
    p = _step(g, _bet(31), [_sig(1, "waiting", 31)], _sharp(p_over=0.485))   # DraftKings moved back
    assert [d[:2] for d in p.decided] == [(1, "gone")]


@pytest.mark.parametrize("source,ev,want", [
    ("dk_exact", 3.0, "confirmed"), ("dk_exact", 2.9, "gone"),
    ("dk_model", 5.0, "confirmed"), ("dk_model", 4.9, "gone"),
    ("sharp_exact", 1.5, "confirmed"), ("sharp_exact", 1.4, "gone"),
    ("dk_exact", 12.1, "gone"), ("pm_mid", 9.0, None)])
def test_the_thresholds_are_the_agents(source, ev, want):
    c = na.Cand("totals", 221.5, "Over", Q, "c", OVER, 0.46, 0.47, 1e5, 0.5, 0.5, source,
                ev=ev, verified=True, depth_usd=500)
    got, _ = sh.judge(c, _sharp(), True, 300, NOW - timedelta(minutes=31))
    assert got == want


def test_what_cannot_be_judged_waits_and_is_not_called_gone():
    c = na.Cand("totals", 221.5, "Over", Q, "c", OVER, 0.46, 0.47, 1e5, 0.5, 0.5, "dk_exact",
                ev=5, verified=True, depth_usd=500)
    then = NOW - timedelta(minutes=31)
    assert sh.judge(c, None, False, 300, then)[0] is None                       # no line
    assert sh.judge(c, _sharp(), False, 300, then)[0] is None                   # a stale one
    assert sh.judge(c, _sharp(at=then), True, 300, then)[0] is None             # the signal's own
    c.depth_usd = 5
    assert sh.judge(c, _sharp(), True, 300, then)[0] is None                    # nothing for sale


def test_odds_over_the_agents_cap_are_gone():
    c = na.Cand("totals", 221.5, "Over", Q, "c", OVER, 0.24, 0.25, 1e5, 0.3, 0.3, "dk_exact",
                ev=8, verified=True, depth_usd=500)
    assert sh.judge(c, _sharp(), True, 300, NOW - timedelta(minutes=31))[0] == "gone"


def test_a_signal_nobody_judged_in_an_hour_is_missed_and_starts_nothing(books):
    books[OVER] = (0.46, 0.47, 500)
    g = _game([_mkt(Q, 0.46, 0.47, 221.5)])
    p = _step(g, _bet(61), [], _sharp())
    assert [d[:2] for d in p.decided] == [(1, "missed")]
    assert [s["seq"] for s in p.new] == [1]


# ── one bet per game, and a second chance only after a no ────────────────────

def test_a_later_edge_opens_a_new_wait_after_gone(books):
    q2 = "Pistons vs. Nets: O/U 222.5"
    books[OVER], books[f"{q2}|0"] = (0.51, 0.52, 500), (0.40, 0.41, 500)
    g = _game([_mkt(Q, 0.51, 0.52, 221.5), _mkt(q2, 0.40, 0.41, 222.5)])
    p = _step(g, _bet(200), [_sig(1, "gone", 200)], _sharp(p_over=0.49))
    (s,) = p.new
    assert (s["seq"], s["source"], s["token_id"], s["signal_ask"]) == (2, "shadow", f"{q2}|0", 0.41)
    assert s["signal_at"] == NOW and s["paper_trade_id"] is None
    assert {seq for seq, _ in p.readings} == {1, 2}      # the agent's token is still followed


@pytest.mark.parametrize("status", ["confirmed", "missed", "too_late"])
def test_no_second_bet_after_anything_but_gone(books, status):
    books[OVER] = (0.40, 0.41, 500)
    g = _game([_mkt(Q, 0.40, 0.41, 221.5)])
    p = _step(g, _bet(200), [_sig(1, status, 200)], _sharp())
    assert p.new == [] and p.decided == [] and len(p.readings) == 1


def test_no_new_wait_that_cannot_end_before_tip_off(books):
    books[OVER] = (0.40, 0.41, 500)
    g = _game([_mkt(Q, 0.40, 0.41, 221.5)], ko=NOW + timedelta(minutes=30))
    assert _step(g, _bet(200), [_sig(1, "gone", 200)], _sharp()).new == []


def test_a_market_outside_the_gates_is_still_followed_without_a_fair_value(books):
    books[OVER] = (0.40, 0.48, 500)
    g = _game([_mkt(Q, 0.40, 0.48, 221.5)])              # 8c wide: the agent would not look at it
    p = _step(g, _bet(35), [_sig(1, "waiting", 35)], _sharp())
    ((_, r),) = p.readings
    assert p.decided == [] and r["pm_ask"] == 0.48 and r["fair"] is None and r["ev_pct"] is None


# ── the same choice as the agent, on the same board ──────────────────────────

def _run_agent(monkeypatch, g, s):
    """nba_agent.run_once itself on this board; what it would have written."""
    placed = []
    monkeypatch.setattr(na, "fetch_pm_games", lambda now: [g])
    monkeypatch.setattr(na, "_conn", lambda: None)
    monkeypatch.setattr(na, "ensure_strategy", lambda c: 28)
    monkeypatch.setattr(na, "bet_games", lambda c, sid: {})
    monkeypatch.setattr(na, "espn_schedule", lambda games: {"d": []})
    monkeypatch.setattr(na, "espn_dk_cache", lambda sched, now: {"data": []})
    monkeypatch.setattr(na, "season_type", lambda game, sched: 2)
    monkeypatch.setattr(na, "load_cache", lambda: None)
    monkeypatch.setattr(na, "sharp_for", lambda game, cache: s)
    monkeypatch.setattr(na, "last_snapshot_written", lambda c, slugs: {})
    monkeypatch.setattr(na, "write_candidates", lambda *a, **k: None)
    monkeypatch.setattr(na, "write_trade",
                        lambda c, sid, game, sharp, cand, *a: placed.append(cand) or 1)
    monkeypatch.setattr(nba_maker, "cycle", lambda *a, **k: None)
    na.run_once(allow_fetch=False)
    return placed[0] if placed else None


def test_a_new_signal_is_the_bet_the_agent_would_place(monkeypatch, books):
    rng, bets = random.Random(28), 0
    for _ in range(150):
        ko = datetime.now(timezone.utc) + timedelta(hours=rng.uniform(1, 20))
        markets = []
        for line in (217.5, 219.5, 221.5, 223.5, 225.5):
            q = f"Pistons vs. Nets: O/U {line}"
            mid = 0.5 - (line - 221.5) * 0.027 + rng.gauss(0, 0.02)
            bid = round(mid, 2)
            markets.append(_mkt(q, bid, round(bid + 0.01, 2), line))
            for i, (b, a) in enumerate(((bid, bid + 0.01), (1 - bid - 0.01, 1 - bid))):
                shift = rng.choice([0, 0, 0.01, -0.01])  # the CLOB moved since Gamma's quote
                books[f"{q}|{i}"] = (round(b + shift, 2), round(a + shift, 2), rng.choice([5, 500, 500, 500]))
        g, s = _game(markets, ko), _sharp(p_over=rng.choice([0.44, 0.46, 0.48, 0.5, 0.52, 0.54, 0.56]))
        theirs = _run_agent(monkeypatch, g, s)
        mine = sh.best_edge(na.candidates(g, s), True, (ko - datetime.now(timezone.utc)).total_seconds() / 60)
        assert (mine and (mine.token_id, mine.ask, mine.ev)) == (theirs and (theirs.token_id, theirs.ask, theirs.ev))
        bets += theirs is not None
    assert 20 < bets < 150                               # both answers were exercised


# ── it cannot reach the agent ────────────────────────────────────────────────

def test_it_writes_its_own_two_tables_and_no_other():
    targets = re.findall(r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM|TRUNCATE|ALTER\s+TABLE)\s+([a-z_]+)", SOURCE)
    assert len(targets) >= 5
    assert set(targets) == {"nba_confirm_signals", "nba_confirm_readings"}


def test_it_uses_none_of_the_agents_writers_and_spends_no_credits():
    used = {n.attr for n in ast.walk(ast.parse(SOURCE))
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "na"}
    assert not used & {"fetch_odds", "write_trade", "write_candidates", "ensure_strategy", "run_once",
                       "settle", "provisional", "ODDS_KEY", "ODDS_CACHE"}
    closes = {n.attr for n in ast.walk(ast.parse(SOURCE))
              if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "pm_close"}
    assert not closes & {"record_live", "fill_from_history"}     # both write paper_trades


def test_it_sets_nothing_on_the_agents_module():
    for n in ast.walk(ast.parse(SOURCE)):
        for t in (n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AugAssign) else []):
            assert not (isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "na")


# ── the reading ──────────────────────────────────────────────────────────────

def test_net_clv_is_the_close_over_the_price_less_the_fee():
    # bought at 0.46 (2.17), closed at 0.49 (2.04): +6.52% less 5% x 0.54
    assert sh.net_clv(0.49, 0.46) == pytest.approx(100 * (0.49 / 0.46 - 1) - 2.7)
    assert sh.net_clv(0.46, 0.46) == pytest.approx(-2.7)


def test_the_verdict_is_read_at_100_and_200_only():
    good, bad = [4.0, 6.0] * 100, [-4.0, -6.0] * 100
    assert sh.verdict(good[:99]).startswith("still collecting: 99 of 100")
    assert sh.verdict(good[:100]).startswith("PASSES on the first 100")
    assert sh.verdict(good[:100] + bad[:60]).startswith("PASSES on the first 100")   # 160 is not a look
    assert sh.verdict(bad[:100]).startswith("FAILS")
    flat = [20.0, -20.0] * 100
    assert sh.verdict(flat[:100]).startswith("UNDECIDED")
    assert sh.verdict(flat).startswith("NOT SHOWN")


def test_another_wait_takes_the_first_reading_after_it():
    r = lambda m, ev, ask=0.47, src="dk_exact": {"minutes_since": m, "ev_pct": ev, "pm_ask": ask,  # noqa: E731
                                                 "fair_source": src}
    assert sh.other_wait([r(5, 9), r(16, 4), r(21, 1)], 15)["minutes_since"] == 16
    assert sh.other_wait([r(16, 2.9)], 15) is None       # not an edge any more
    assert sh.other_wait([r(50, 9)], 15) is None         # no reading near 15 minutes
    assert sh.other_wait([r(16, 4, src="dk_model")], 15) is None
    assert sh.other_wait([r(16, None, src=None)], 15) is None


def test_the_result_needs_a_named_winner():
    assert sh.verdict_of({"tokens": [{"token_id": 1, "winner": True}, {"token_id": 2, "winner": False}]}) \
        == {"1": 1.0, "2": 0.0}
    assert sh.verdict_of({"closed": True, "tokens": [{"token_id": 1, "price": 0.5}, {"token_id": 2, "price": 0.5}]}) \
        == {"1": 0.5, "2": 0.5}
    assert sh.verdict_of({"tokens": [{"token_id": 1, "price": 0.99}, {"token_id": 2, "price": 0.01}]}) is None


def test_a_quiet_clob_decides_nothing(books):            # no token answers
    g = _game([_mkt(Q, 0.46, 0.47, 221.5)])
    p = _step(g, _bet(35), [_sig(1, "waiting", 35)], _sharp())
    assert p.decided == [] and p.readings == [] and p.new == []
