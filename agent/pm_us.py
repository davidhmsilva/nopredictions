"""pm_us.py — Polymarket US, the venue the product trades (since 2026-11-30).

The ONE place that talks to Polymarket US. Everything here reads the public
gateway, which needs no key (`https://gateway.polymarket.us`, measured
2026-11-30: answers from Portugal, 25 requests/s per IP). Trading and the
WebSocket streams live on `api.polymarket.us` behind a KYC'd US account; this
project paper-trades, so it never goes there.

How Polymarket US differs from polymarket.com (Gamma + CLOB), and why the
runners cannot just swap a URL:

  * A market is ONE instrument with a long and a short side, named by a
    **slug** — no token ids, no condition ids. 1X2 is three markets
    `atc-<league>-<home>-<away>-<date>-{<home>|draw|<away>}`; Over/Under 2.5 is
    `tsc-…-2pt5` with Over = long and Under = short.
  * The book (`/v1/markets/{slug}/book`) is the LONG side's. The short side is
    the mirror: its ask is 1 − the long's best bid, its bid 1 − the long's ask.
  * Settlement (`/v1/markets/{slug}/settlement`) is the long side's price:
    1 or 0. A 404 means "not settled yet", not "no market".
  * The league is the event's series slug (`epl`, `lal`, …), not a set of tags.
    So a Lab league maps to exactly one slug, and nothing is matched on a
    substring.
  * Cloudflare answers a burst with a plain-text 429 ("error code: 1015"), not
    JSON. Every call backs off on it and returns None rather than raising.

The fee (docs.polymarket.us/fees, read 2026-11-30): API takers pay
0.0695 × contracts × p(1−p), and from 2026-11-21 to 2026-12-31 get 70% of it
back. `fee_rate(at)` carries that date, so a paper trade is charged what an
API trade placed at that moment would have cost.

Failures are None, never "empty": a feed that did not answer is not a feed
that said "no games" (the espn_stats rule).
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta, timezone

import requests

log = logging.getLogger("pm_us")

GATEWAY = "https://gateway.polymarket.us"
VENUE = "polymarket_us"            # paper_trades.venue, pm_markets.platform, lab_decisions.venue

TIMEOUT_S = 15
RETRIES = 3
# The documented limit is 25 requests/s per IP, shared by every process on the
# host. Bursts well under it (roughly 10-15/s for a minute) drew Cloudflare's 1015
# on 2026-11-30, and the ban outlasted several minutes, so each process keeps to
# 4/s. A pre-match cycle (29 leagues + one read per fixture in the window) still
# takes seconds. Not measured further: raise it only with a measurement.
MIN_INTERVAL_S = 0.25

# ── fees ─────────────────────────────────────────────────────────────────────

API_TAKER_FEE = 0.0695             # API takers, any volume (docs.polymarket.us/fees)
API_REBATE = 0.70                  # 70% of API taker fees back…
# …through 2026-12-31 23:59:59 America/New_York, i.e. 2027-01-01 05:00 UTC.
# "We intend to extend the program based on how it performs": when they do,
# move this date, and every trade from then on is charged the new way.
API_REBATE_ENDS = datetime(2027, 1, 1, 5, 0, tzinfo=timezone.utc)


def fee_rate(at: datetime | None = None) -> float:
    """The taker fee coefficient an API trade placed at `at` pays, net of any
    rebate in force. Fee per contract = rate × p × (1 − p)."""
    at = at or datetime.now(timezone.utc)
    if at < API_REBATE_ENDS:
        return round(API_TAKER_FEE * (1.0 - API_REBATE), 5)     # 0.02085
    return API_TAKER_FEE


def cost_per_share(ask: float, rate: float) -> float:
    """What one contract bought at `ask` costs, fee included."""
    return ask + rate * ask * (1.0 - ask)


def sale_per_share(bid: float, rate: float) -> float:
    """What one contract sold at `bid` brings in, fee taken out."""
    return bid - rate * bid * (1.0 - bid)


# ── leagues ──────────────────────────────────────────────────────────────────

# Lab league code → Polymarket US league slug. Each one checked on 2026-11-30
# against /v2/sports AND a real event title from /v2/leagues/{slug}/events
# (Coventry v Ipswich for epl, Catanzaro v Avellino for srb, Farul v FCSB for
# slr…). Out, on purpose:
#   * SCO-CH, SCO-L1, SCO-L2 — Polymarket US lists no Scottish league below the
#     Premiership.
#   * DEN-SL — there is a `sld` "Superliga" and an `slr` "SuperLiga". slr is
#     Romania's (Farul v FCSB); sld had no fixture to prove it is Denmark's.
#     Add it the day an event title does.
# A league with no fixture today (bel1, csl, lmx, lpa: winter breaks) stays in:
# its name is unambiguous, and an empty league trades nothing.
PM_US_LEAGUES: dict[str, str] = {
    "ENG-PR": "epl",   "ENG-CH": "eflch", "ENG-L1": "efl1", "ENG-L2": "efl2",
    "ENG-CON": "engnl",
    "ESP-LL": "lal",   "ESP-L2": "lal2",
    "ITA-SA": "sea",   "ITA-SB": "srb",
    "GER-BL1": "bun",  "GER-BL2": "bun2",
    "FRA-L1": "lg1",   "FRA-L2": "lig2",
    "NED-ED": "ere",   "POR-PL": "ligpor", "BEL-JPL": "bel1", "TUR-SL": "tsl",
    "GRE-SL": "grsl",  "SCO-PR": "scp",
    "USA-MLS": "mls",  "ARG-PD": "lpa",    "BRA-SA": "bra",   "MEX-LMX": "lmx",
    "JPN-J1": "j1",    "SWE-AL": "alsv",   "NOR-EL": "els",   "RUS-PL": "rpl",
    "CHN-CSL": "csl",  "AUT-BL": "atbl",
}
LAB_CODE_OF: dict[str, str] = {slug: code for code, slug in PM_US_LEAGUES.items()}


def lab_code(event: dict) -> str | None:
    """The Lab league an event belongs to, from its series slug.

    Series slugs carry a season on the big leagues (`epl-2025`, `lal-2025`) and
    not on the rest (`efl1`, `srb`), so the season suffix is dropped first."""
    series = str(event.get("seriesSlug") or "").strip().lower()
    if series in LAB_CODE_OF:
        return LAB_CODE_OF[series]
    base = re.sub(r"-\d{4}$", "", series)
    return LAB_CODE_OF.get(base)


# ── the network ──────────────────────────────────────────────────────────────

_session = requests.Session()
_last_call = [0.0]
# After a 429 that outlasted its retries, every call answers None for this long
# instead of waiting out its own retries: a banned cycle ends in seconds, not in
# 7 s × every fixture, and the next cron run tries again.
BACKOFF_AFTER_BAN_S = 60.0
_banned_until = [0.0]


def _pace() -> None:
    wait = _last_call[0] + MIN_INTERVAL_S - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last_call[0] = time.monotonic()


def _get(path: str, params: dict | None = None) -> tuple[int, object] | None:
    """(status, parsed JSON) — or None when the gateway could not be read.
    A 404 is returned, not swallowed: on /settlement it means "not yet"."""
    if time.monotonic() < _banned_until[0]:
        return None
    limited = False
    for attempt in range(RETRIES):
        _pace()
        try:
            r = _session.get(GATEWAY + path, params=params, timeout=TIMEOUT_S)
        except requests.RequestException as exc:
            log.warning(f"[pm_us] {path}: {exc.__class__.__name__}")
            time.sleep(1 + attempt)
            continue
        if r.status_code == 429:                    # Cloudflare 1015: plain text
            limited = True
            time.sleep(2 ** attempt)
            continue
        limited = False
        if r.status_code >= 500:
            time.sleep(1 + attempt)
            continue
        try:
            return r.status_code, r.json()
        except ValueError:
            log.warning(f"[pm_us] {path}: {r.status_code} not JSON")
            return None
    if limited:
        _banned_until[0] = time.monotonic() + BACKOFF_AFTER_BAN_S
        log.warning(f"[pm_us] {path}: rate-limited (429) after {RETRIES} tries; "
                    f"no Polymarket US calls for {BACKOFF_AFTER_BAN_S:.0f}s")
    else:
        log.warning(f"[pm_us] {path}: gave up after {RETRIES} tries")
    return None


def _ts(raw) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None


def kickoff_of(event: dict) -> datetime | None:
    return _ts(event.get("startTime") or event.get("startDate"))


def league_events(slug: str, limit: int = 100) -> list[dict] | None:
    """Every listed event of one league (main markets only: the 1X2), or None
    when the gateway did not answer."""
    out: list[dict] = []
    for offset in range(0, 1000, limit):
        got = _get(f"/v2/leagues/{slug}/events", {"limit": limit, "offset": offset})
        if got is None or got[0] != 200 or not isinstance(got[1], dict):
            return None if not out else out
        batch = got[1].get("events") or []
        out.extend(batch)
        if len(batch) < limit:
            break
    return out


def event(slug: str) -> dict | None:
    """One event with ALL its markets (Over/Under, BTTS, half-time…), or None."""
    got = _get(f"/v1/events/slug/{slug}")
    if got is None or got[0] != 200 or not isinstance(got[1], dict):
        return None
    return got[1].get("event") or got[1]


def upcoming(now: datetime, horizon: datetime, leagues=None) -> list[dict] | None:
    """Soccer events of the mapped leagues kicking off in (now, horizon], not
    live, not over, each with a `lab_code`, as the sport listing gives them:
    the 1X2 only. `event(slug)` has the rest (Over/Under…), one request a
    fixture, so a caller asks for it only where a rule needs it.

    One paged listing of the whole sport (~6 requests for ~570 events), not a
    request per league: Cloudflare bans an IP well under the documented rate
    (pm_us.MIN_INTERVAL_S). None when the listing could not be read at all (a
    dead gateway is not a quiet day)."""
    want = set(leagues or PM_US_LEAGUES)
    evs = soccer_events()
    if evs is None:
        return None
    out = []
    for ev in evs:
        code = lab_code(ev)
        ko = kickoff_of(ev)
        if code in want and ko and now < ko <= horizon and not ev.get("live") \
                and not ev.get("ended") and not ev.get("closed"):
            out.append({**ev, "lab_code": code})
    return out


def soccer_events(limit: int = 100, pages: int = 10) -> list[dict] | None:
    """Every listed soccer event, any league, with its main markets."""
    out: list[dict] = []
    for page in range(pages):
        got = _get("/v2/sports/soccer/events", {"limit": limit, "offset": page * limit})
        if got is None or got[0] != 200 or not isinstance(got[1], dict):
            return None if not out else out
        batch = got[1].get("events") or []
        out.extend(batch)
        if len(batch) < limit:
            break
    return out


def fixtures_for_live(now: datetime | None = None, ahead_h: float = 3.0) -> list[dict] | None:
    """The soccer fixtures a live rule could trade: in play now, or kicking off
    within `ahead_h` hours (so kick-off prices can be read before the whistle).
    Shaped like pressure_agent's Polymarket fixtures — title, kickoff, markets —
    plus slug, lab_code, live, score."""
    now = now or datetime.now(timezone.utc)
    evs = soccer_events()
    if evs is None:
        return None
    out = []
    for ev in evs:
        ko = kickoff_of(ev)
        if ko is None or ev.get("ended") or ev.get("closed"):
            continue
        if not ev.get("live") and not (now < ko <= now + timedelta(hours=ahead_h)):
            continue
        out.append({**ev, "kickoff": ko, "lab_code": lab_code(ev)})
    return out


# ── reading markets ──────────────────────────────────────────────────────────

WINNER = "soccer_team_full_time_winner"
TOTAL = "soccer_team_full_game_total"
_LINE_RE = re.compile(r"-(\d+)pt(\d+)$")


def line_of(slug: str) -> float | None:
    """`tsc-…-2pt5` → 2.5."""
    m = _LINE_RE.search(slug or "")
    return float(f"{m.group(1)}.{m.group(2)}") if m else None


def _f(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _side(m: dict, long: bool) -> dict | None:
    for s in m.get("marketSides") or []:
        if bool(s.get("long")) is long:
            return s
    return None


def _mid(m: dict) -> float | None:
    """The long side's mid from the listing: its `price` is the best bid and
    its `quote` the best ask (checked against /book, 2026-11-30)."""
    s = _side(m, True)
    if not s:
        return None
    bid, ask = _f(s.get("price")), _f((s.get("quote") or {}).get("value"))
    if bid is None or ask is None or not 0.0 < bid <= ask < 1.0:
        return None
    return 0.5 * (bid + ask)


def _leg(m: dict, long: bool) -> dict | None:
    s = _side(m, long)
    if s is None or m.get("closed") or m.get("active") is False:
        return None
    mid = _mid(m)
    return {"slug": m["slug"], "side": "long" if long else "short",
            "question": m.get("question") or "", "outcome": s.get("description") or "",
            "team": ((s.get("team") or {}).get("name")),
            "mid": (mid if long else (None if mid is None else 1.0 - mid))}


def parse_markets(event: dict) -> dict:
    """The markets a Lab spec can buy: the three 1X2 legs and O/U 2.5, in the
    shape lab_strategy_runner.parse_markets always had —
    {"win": {team: leg}, "draw": leg, "ou25": {"over": leg, "under": leg}}.

    Families come from `sportsMarketType` only: a first-half winner market has
    the same `atc-` prefix and the same question shape. Sides come from
    `marketSides[].long`, never their order. The winner market of a team is the
    one whose LONG side names that team; the draw is the winner market with no
    team on it."""
    out: dict = {"win": {}, "draw": None, "ou25": None}
    for m in event.get("markets") or []:
        kind = m.get("sportsMarketType")
        if kind == WINNER:
            leg = _leg(m, True)
            if leg is None:
                continue
            if leg["team"]:
                out["win"][leg["team"]] = leg
            elif m.get("slug", "").endswith("-draw"):
                out["draw"] = leg
        elif kind == TOTAL and line_of(m.get("slug")) == 2.5:
            over, under = _leg(m, True), _leg(m, False)
            if over and under:
                out["ou25"] = {"over": over, "under": under}
    return out


def total_leg(event: dict, line: float, over: bool = True) -> dict | None:
    """The full-game goals total at `line` (Over = long), for a live "one more
    goal" rule."""
    for m in event.get("markets") or []:
        if m.get("sportsMarketType") == TOTAL and line_of(m.get("slug")) == line:
            return _leg(m, over)
    return None


def win_mids(event: dict) -> dict[str, float]:
    """{team name: long mid} for the two win markets — the kick-off price a
    favourite / underdog rule reads. Sides are NOT resolved here."""
    return {name: leg["mid"] for name, leg in parse_markets(event)["win"].items()
            if leg.get("mid")}


# ── books, settlement, history ───────────────────────────────────────────────

BOOK_LEVELS = 5


def _levels(rows) -> list[tuple[float, float]]:
    out = []
    for r in rows or []:
        px, qty = _f((r.get("px") or {}).get("value")), _f(r.get("qty"))
        if px is not None and qty is not None and qty > 0:
            out.append((px, qty))
    return out


def parse_book(raw: dict, side: str = "long") -> dict | None:
    """A /book response → {best_bid, best_ask, bid_depth_usd, ask_depth_usd}
    for the side being traded, or None when that side has no two-sided book.

    Depth is notional over the top five levels, as the CLOB reader did. On the
    short side every level is mirrored: buying short at 1 − x is selling long
    into a bid at x, so the short's asks are the long's bids."""
    md = (raw or {}).get("marketData") or {}
    bids = sorted(_levels(md.get("bids")), key=lambda x: -x[0])
    asks = sorted(_levels(md.get("offers")), key=lambda x: x[0])
    if side == "short":
        bids, asks = ([(1.0 - p, q) for p, q in asks], [(1.0 - p, q) for p, q in bids])
    if not bids or not asks:
        return None
    top_a, top_b = asks[:BOOK_LEVELS], bids[:BOOK_LEVELS]
    return {
        "best_bid": round(bids[0][0], 4), "best_ask": round(asks[0][0], 4),
        "ask_depth_usd": round(sum(p * q for p, q in top_a), 2),
        "bid_depth_usd": round(sum(p * q for p, q in top_b), 2),
    }


def book(slug: str, side: str = "long") -> dict | None:
    got = _get(f"/v1/markets/{slug}/book")
    if got is None or got[0] != 200 or not isinstance(got[1], dict):
        return None
    return parse_book(got[1], side)


def settlement(slug: str) -> float | None:
    """The long side's settlement price (1.0 or 0.0), or None while unsettled
    or unreadable."""
    got = _get(f"/v1/markets/{slug}/settlement")
    if got is None or got[0] != 200 or not isinstance(got[1], dict):
        return None
    return _f(got[1].get("settlement"))


def won(settled: float | None, side: str) -> bool | None:
    """Did a position on `side` win, given the long side's settlement price?"""
    if settled is None:
        return None
    if settled not in (0.0, 1.0):
        return None                 # a void or partial settlement is not a win or a loss
    return (settled == 1.0) if side == "long" else (settled == 0.0)


MAX_STALE_S = 300                  # same bar as pm_close.MAX_STALE_S


def close_at(slug: str, kickoff: datetime, side: str = "long") -> tuple[int, float] | None:
    """(unix ts, mid) of the last price-history point at or before kick-off for
    `side`, at most five minutes old and never 0 or 1 — pm_close's rules.

    `longPrice` is the long ask and `shortPrice` 1 − the long bid, so the long
    mid is (longPrice + 1 − shortPrice) / 2."""
    ko = int(kickoff.timestamp())
    got = _get("/v1/price-history", {"symbol": slug, "timestamp.startTimestamp": ko - 1800,
                                     "timestamp.endTimestamp": ko, "fidelity": 1})
    if got is None or got[0] != 200 or not isinstance(got[1], dict):
        return None
    pts = []
    for p in got[1].get("history") or []:
        t, lp, sp = p.get("timestamp"), _f(p.get("longPrice")), _f(p.get("shortPrice"))
        if t is None or lp is None or sp is None or int(t) > ko:
            continue
        pts.append((int(t), 0.5 * (lp + 1.0 - sp)))
    if not pts:
        return None
    t, mid = max(pts)
    if side == "short":
        mid = 1.0 - mid
    if ko - t > MAX_STALE_S or not 0.0 < mid < 1.0:
        return None
    return t, round(mid, 4)
