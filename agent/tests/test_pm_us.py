"""pm_us — the Polymarket US reader the product's agents trade on.

Fixtures are real gateway responses recorded on 2026-11-30 and trimmed
(tests/fixtures/pm_us/): Coventry v Ipswich (EPL, 2026-12-01) with its 1X2,
goal totals, first-half winners, corners and BTTS; the book of its Coventry
market; a live Serie C match; and a 404 from /settlement.

Each test pins a way a paper trade could silently become a different bet: the
first-half market taken for the full match, Under taken for Over, the long
book read as the short, a 404 read as a loss.
"""

import json
import os
import sys
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pm_us  # noqa: E402

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "pm_us")


def _load(name):
    with open(os.path.join(FIX, name)) as f:
        return json.load(f)


@pytest.fixture
def event():
    return _load("event_epl_cov_ips.json")


# ── markets ──────────────────────────────────────────────────────────────────

def test_parse_markets_takes_the_full_time_1x2(event):
    mk = pm_us.parse_markets(event)
    assert set(mk["win"]) == {"Coventry City FC", "Ipswich Town FC"}
    assert mk["win"]["Coventry City FC"]["slug"] == "atc-epl-cov-ips-2026-12-01-cov"
    assert mk["win"]["Ipswich Town FC"]["slug"] == "atc-epl-cov-ips-2026-12-01-ips"
    assert mk["draw"]["slug"] == "atc-epl-cov-ips-2026-12-01-draw"
    for leg in list(mk["win"].values()) + [mk["draw"]]:
        assert leg["side"] == "long"


def test_first_half_winner_is_never_the_match(event):
    """Same `atc-` prefix, same question shape: only sportsMarketType tells them apart."""
    mk = pm_us.parse_markets(event)
    slugs = {leg["slug"] for leg in mk["win"].values()} | {mk["draw"]["slug"]}
    assert not any("-fh-" in s for s in slugs)


def test_ou25_is_the_2pt5_total_over_long_under_short(event):
    ou = pm_us.parse_markets(event)["ou25"]
    assert ou["over"]["slug"] == ou["under"]["slug"] == "tsc-epl-cov-ips-2026-12-01-2pt5"
    assert (ou["over"]["side"], ou["over"]["outcome"]) == ("long", "Over")
    assert (ou["under"]["side"], ou["under"]["outcome"]) == ("short", "Under")


def test_corners_never_pass_for_goals(event):
    mk = pm_us.parse_markets(event)
    assert "cor" not in mk["ou25"]["over"]["slug"]


def test_listing_mid_is_bid_and_ask_of_the_long_side(event):
    mk = pm_us.parse_markets(event)
    assert mk["win"]["Coventry City FC"]["mid"] == pytest.approx(0.405)
    assert mk["ou25"]["over"]["mid"] == pytest.approx(0.575)
    assert mk["ou25"]["under"]["mid"] == pytest.approx(0.425)


def test_total_leg_for_a_live_next_goal(event):
    leg = pm_us.total_leg(event, 1.5)
    assert leg["slug"] == "tsc-epl-cov-ips-2026-12-01-1pt5" and leg["side"] == "long"
    assert pm_us.total_leg(event, 7.5) is None


def test_closed_market_is_not_a_leg(event):
    for m in event["markets"]:
        if m["slug"].endswith("-draw") and "fh" not in m["slug"]:
            m["closed"] = True
    assert pm_us.parse_markets(event)["draw"] is None


def test_line_of():
    assert pm_us.line_of("tsc-epl-cov-ips-2026-12-01-2pt5") == 2.5
    assert pm_us.line_of("tsc-epl-cov-ips-2026-12-01-0pt5") == 0.5
    assert pm_us.line_of("atc-epl-cov-ips-2026-12-01-cov") is None


# ── leagues ──────────────────────────────────────────────────────────────────

def test_league_from_series_slug_with_and_without_season(event):
    assert pm_us.lab_code(event) == "ENG-PR"                     # "epl-2025"
    assert pm_us.lab_code({"seriesSlug": "efl1"}) == "ENG-L1"
    assert pm_us.lab_code({"seriesSlug": "slr"}) is None         # Romania, not Denmark
    assert pm_us.lab_code({"seriesSlug": "sercb"}) is None


def test_league_map_is_one_to_one():
    assert len(set(pm_us.PM_US_LEAGUES.values())) == len(pm_us.PM_US_LEAGUES)


def test_live_event_carries_score_and_minute():
    live = _load("event_live.json")
    assert live["live"] is True and live["ended"] is False
    assert live["score"] and live["elapsed"]


# ── books ────────────────────────────────────────────────────────────────────

def test_long_book():
    b = pm_us.parse_book(_load("book_cov.json"), "long")
    assert (b["best_bid"], b["best_ask"]) == (0.40, 0.41)
    assert b["ask_depth_usd"] == pytest.approx(
        0.41 * 16005.13 + 0.42 * 29711.37 + 0.43 * 8177 + 0.44 * 8979 + 0.45 * 4610, abs=0.01)


def test_short_book_is_the_mirror():
    """Buying the short at 1 − x is selling the long into its bid at x."""
    b = pm_us.parse_book(_load("book_cov.json"), "short")
    assert (b["best_bid"], b["best_ask"]) == (0.59, 0.60)
    assert b["ask_depth_usd"] == pytest.approx(
        0.60 * 11280.06 + 0.61 * 11855.13 + 0.62 * 6017 + 0.63 * 9264 + 0.64 * 4632, abs=0.01)


def test_one_sided_book_is_no_book():
    raw = _load("book_cov.json")
    raw["marketData"]["bids"] = []
    assert pm_us.parse_book(raw, "long") is None
    assert pm_us.parse_book(raw, "short") is None


# ── settlement ───────────────────────────────────────────────────────────────

def test_settlement_sides():
    assert pm_us.won(1.0, "long") is True and pm_us.won(1.0, "short") is False
    assert pm_us.won(0.0, "long") is False and pm_us.won(0.0, "short") is True


def test_unsettled_or_void_is_neither():
    assert pm_us.won(None, "long") is None
    assert pm_us.won(0.5, "long") is None


def test_settlement_404_is_not_a_loss(monkeypatch):
    rec = _load("settlement_404.json")
    monkeypatch.setattr(pm_us, "_get", lambda path, params=None: (rec["status"], rec["body"]))
    assert pm_us.settlement("atc-epl-cov-ips-2026-12-01-cov") is None


def test_settlement_reads_the_price(monkeypatch):
    monkeypatch.setattr(pm_us, "_get", lambda path, params=None: (200, {"slug": "x", "settlement": 1}))
    assert pm_us.settlement("x") == 1.0


def test_dead_gateway_is_none_not_empty(monkeypatch):
    monkeypatch.setattr(pm_us, "_get", lambda path, params=None: None)
    assert pm_us.league_events("epl") is None
    assert pm_us.upcoming(datetime(2026, 12, 1, tzinfo=timezone.utc),
                          datetime(2026, 12, 2, tzinfo=timezone.utc)) is None
    assert pm_us.book("x") is None


# ── price at kick-off ────────────────────────────────────────────────────────

def _history(points):
    return lambda path, params=None: (200, {"history": [
        {"timestamp": t, "longPrice": lp, "shortPrice": sp} for t, lp, sp in points]})


def test_close_is_the_last_mid_before_kickoff(monkeypatch):
    ko = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)
    k = int(ko.timestamp())
    monkeypatch.setattr(pm_us, "_get", _history([(k - 120, 0.41, 0.60), (k - 60, 0.43, 0.58),
                                                 (k + 60, 0.70, 0.31)]))
    t, mid = pm_us.close_at("s", ko)
    assert t == k - 60 and mid == pytest.approx(0.425)
    assert pm_us.close_at("s", ko, "short")[1] == pytest.approx(0.575)


def test_stale_close_is_refused(monkeypatch):
    ko = datetime(2026, 12, 1, 20, 0, tzinfo=timezone.utc)
    k = int(ko.timestamp())
    monkeypatch.setattr(pm_us, "_get", _history([(k - 900, 0.41, 0.60)]))
    assert pm_us.close_at("s", ko) is None


# ── fees ─────────────────────────────────────────────────────────────────────

def test_fee_rate_carries_the_rebate_until_new_year_eastern():
    assert pm_us.fee_rate(datetime(2026, 12, 15, tzinfo=timezone.utc)) == pytest.approx(0.02085)
    # 23:59 ET on 12-31 is 04:59 UTC on 01-01: still inside the program
    assert pm_us.fee_rate(datetime(2027, 1, 1, 4, 59, tzinfo=timezone.utc)) == pytest.approx(0.02085)
    assert pm_us.fee_rate(datetime(2027, 1, 1, 5, 0, tzinfo=timezone.utc)) == pytest.approx(0.0695)


def test_cost_and_sale_per_share():
    assert pm_us.cost_per_share(0.5, 0.02085) == pytest.approx(0.5 + 0.02085 * 0.25)
    assert pm_us.sale_per_share(0.5, 0.02085) == pytest.approx(0.5 - 0.02085 * 0.25)


# ── rate limit ───────────────────────────────────────────────────────────────

class _Resp:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError("error code: 1015")       # Cloudflare's 429 is plain text
        return self._body


def test_a_ban_stops_the_cycle_instead_of_waiting_per_call(monkeypatch):
    calls = []
    monkeypatch.setattr(pm_us.time, "sleep", lambda s: None)
    monkeypatch.setattr(pm_us, "_banned_until", [0.0])
    monkeypatch.setattr(pm_us._session, "get", lambda url, **kw: calls.append(url) or _Resp(429))
    assert pm_us.book("a") is None
    assert len(calls) == pm_us.RETRIES
    # Inside the back-off every call is None at once, with no request made.
    assert pm_us.book("b") is None and pm_us.settlement("c") is None
    assert len(calls) == pm_us.RETRIES


def test_a_429_then_an_answer_is_an_answer(monkeypatch):
    seq = [_Resp(429), _Resp(200, {"slug": "x", "settlement": 0})]
    monkeypatch.setattr(pm_us.time, "sleep", lambda s: None)
    monkeypatch.setattr(pm_us, "_banned_until", [0.0])
    monkeypatch.setattr(pm_us._session, "get", lambda url, **kw: seq.pop(0))
    assert pm_us.settlement("x") == 0.0
    assert pm_us._banned_until[0] == 0.0
