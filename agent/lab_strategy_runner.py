"""lab_strategy_runner.py — paper-trade the agents users deployed from Create.

A user describes an idea on Create, sees its strategy and backtest, and deploys
it (`strategies` with source='lab', db/049) — or copies someone else's from the
Marketplace, which is the same row under a new owner. This is what "deployed"
means: every cycle, each running spec is held against today's Polymarket US
football boards (pm_us.py), and a fixture that fits gets one paper trade — 1u at
the real ask, plus the API taker fee of that day, logged before kickoff,
settled on the side of the market that was bought.

Polymarket US since 2026-11-30 (db/092), by the operator's direction: the
product's market is the US. Trades placed before that were on polymarket.com
(Gamma + CLOB) and are marked so (`paper_trades.venue = 'polymarket'`); the
ones still open settle there, by the CLOB token, until none is left.

    cd agent && source ../ingest/.venv/bin/activate
    python lab_strategy_runner.py --once --dry-run    # one cycle, no writes
    python lab_strategy_runner.py --once              # one cycle
    python lab_strategy_runner.py --settle            # settle finished trades

Driven by cron through cron_guard.sh — a short job that exits, so it can never
stack the way a forever-loop can.

WHAT IT WILL NOT DO, each a way the live trade would silently stop being the
rule the user tested:

  * Trade a competition the backtest never saw. "All leagues" in the Lab means
    the leagues in bt_features, which are exactly the ones Polymarket US lists
    (pm_us.PM_US_LEAGUES), and for Over/Under only those with Over/Under
    prices in it.
  * Enter early. The backtest bought at Pinnacle's CLOSE, so entries wait for
    the last ENTRY_WINDOW_MIN minutes before kickoff.
  * Trust Polymarket's title order for home and away. NBA titles are
    "Away vs. Home" and a side error inverts the bet rather than blunting it,
    so any rule that depends on sides (home/away, favourite, a named team)
    needs ESPN to confirm the orientation or the fixture is skipped.
  * Buy into a broken book. The 100-game review found the spread, not the
    depth, is what separates a price from a parked order.
  * Settle by "first outcome won". The resolver does that, which is a LOSS
    recorded as a win on an Under. Settled here by the side actually bought
    (an Under is the SHORT side of the 2.5 total, and wins when it settles 0).
  * Leave the fee out. A Polymarket US API taker pays rate × p(1−p) a contract
    (pm_us.fee_rate: 0.02085 while the 70% rebate runs, 0.0695 after), so
    `entry_odds` is what the stake bought net of it, and the payout follows.
  * Guess a team's form. Everything a spec can ask about a team's recent games
    (rest, the last 5, its last game, its runs) is read live from ESPN, by the
    backtest's own definitions (`form_of`). A team whose history cannot be read,
    or is too short to answer, fails the rule — exactly as a NULL fails it in
    the backtest.
  * Evaluate anything else it cannot compute. Such a spec is paused with the
    reason written to `run_blocker`, where the site shows it.

Paper only. Nothing in this file can place an order.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

import psycopg2
import psycopg2.extras
import requests
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../ingest/.env"))

import db_txn                                                      # noqa: E402
import espn_stats                                                  # noqa: E402
from fixture_match import MIN_SIDE_SCORE, team_score               # noqa: E402
import pm_close                                                    # noqa: E402
import pm_us                                                       # noqa: E402

log = logging.getLogger("lab_runner")

DATABASE_URL = os.getenv("DATABASE_URL")
# polymarket.com, only to settle and price the trades placed there before
# 2026-11-30. Nothing new is bought on it.
CLOB = "https://clob.polymarket.com"
VENUE = pm_us.VENUE

# The season being traded, as a Lab season START year (2026-27 → 2026).
CURRENT_SEASON = 2026
ENTRY_WINDOW_MIN = 45          # enter only this close to kickoff
MAX_SPREAD = 0.05              # ask − bid; wider and the quote is not a price
MIN_ASK_DEPTH_USD = 50.0       # notional on the top five ask levels
MIN_ASK, MAX_ASK = 0.02, 0.98
STAKE_UNITS = 1.0

# What a spec can ask about a team's recent games, each under home_ and away_.
# Read live since 2026-10-30 (they used to pause the agent: the most natural
# ideas — "in poor form", "on short rest" — could be tested and never deployed).
TEAM_FIGURES = (
    "rest_days", "form_pts5", "avg_tg5", "avg_gf5", "avg_ga5", "venue_pts5",
    "last_gd", "win_run", "unbeaten_run", "loss_run", "winless_run",
)
FORM_FILTERS = tuple(f"{side}_{name}" for side in ("home", "away") for name in TEAM_FIGURES)
RUN_CAP = 10                   # a run is counted this far back, on both sides (db/083)

# The Lab's leagues are the ones Polymarket US lists, one series slug each
# (pm_us.PM_US_LEAGUES, checked against real fixtures on 2026-11-30). Scottish
# Championship, League One and Two and the Danish Superliga left the Lab that
# day: Polymarket US lists no market in them, so a backtest counting them would
# count bets no agent can place. Same list as LEAGUES in site/app/lib/backtest.ts
# and refresh_bt_features (db/092).
LAB_CODES = frozenset(pm_us.PM_US_LEAGUES)

# Football-Data's extra-league files carry a 1X2 close and nothing else: no
# Over/Under, no opening price. So an Over/Under rule has never been tested on
# these, and "all leagues" must not start trading them because Polymarket lists the
# market. Same list as NO_OU_LEAGUES in site/app/lib/backtest.ts.
NO_OU_HISTORY = frozenset({
    "USA-MLS", "ARG-PD", "BRA-SA", "MEX-LMX", "JPN-J1", "SWE-AL", "NOR-EL", "RUS-PL",
    "CHN-CSL", "AUT-BL",
})

# Where ESPN can confirm home/away. A league missing here can still run a rule
# that does not care about sides (draw, over, under), and nothing else.
#
# ⚠️ Scottish League One and Two were out on purpose before they left the Lab:
#    ESPN answers sco.3 and sco.4 happily, with the 2025-26 season frozen on
#    2025-09-27 (checked 2026-10-31). A code answering is not a code being current.
ESPN_CODE = {
    "ENG-PR": "eng.1", "ENG-CH": "eng.2", "ENG-L1": "eng.3", "ENG-L2": "eng.4",
    "ENG-CON": "eng.5",
    "ESP-LL": "esp.1", "ESP-L2": "esp.2", "ITA-SA": "ita.1", "ITA-SB": "ita.2",
    "GER-BL1": "ger.1", "GER-BL2": "ger.2", "FRA-L1": "fra.1", "FRA-L2": "fra.2",
    "NED-ED": "ned.1", "POR-PL": "por.1", "BEL-JPL": "bel.1", "TUR-SL": "tur.1",
    "GRE-SL": "gre.1",
    "SCO-PR": "sco.1",
    "USA-MLS": "usa.1", "ARG-PD": "arg.1", "BRA-SA": "bra.1", "MEX-LMX": "mex.1",
    "JPN-J1": "jpn.1", "SWE-AL": "swe.1", "NOR-EL": "nor.1", "RUS-PL": "rus.1",
    "CHN-CSL": "chn.1", "AUT-BL": "aut.1",
}

# ESPN codes whose `season=2025` means the calendar year 2025. Every other league
# here starts in the second half of the year, or names its season by that year
# (mex.1's 2025 is 2025-26, and jpn.1's 2026 is 2026-27, from February 2026).
CALENDAR_YEAR_ESPN = frozenset({"usa.1", "arg.1", "bra.1", "swe.1", "nor.1", "chn.1"})

_TITLE_RE = re.compile(r"^(.+?)\s+vs\.?\s+(.+?)$", re.I)


# ── the spec ─────────────────────────────────────────────────────────────────

def run_blocker(spec: dict) -> str | None:
    """Why this spec cannot run live, or None. Same wording as the site
    (runBlocker in site/app/lib/agents.ts); this file is the authority: it
    re-checks every running spec and writes run_blocker itself."""
    if spec.get("market") not in ("1x2", "ou25"):
        return ("NBA ideas are backtest-only: the NBA data ends in 2021-22 and "
                "there are no NBA boards this agent trades.")
    end = spec.get("season_end")
    if end is not None and end < CURRENT_SEASON - 1:
        return (f"Tested only up to the {end}-{str(end + 1)[2:]} season; running it "
                "today would trade outside what was tested.")
    if spec.get("side") in RELATIVE_SIDES and not spec.get("team") and not (
            spec.get("side") == "team" and spec.get("fav_status")):
        return ("This rule does not say which team it backs: it has to name one, "
                "or say the favourite or the underdog.")
    leagues = spec.get("leagues")
    if leagues and not LAB_CODES.intersection(leagues):
        return ("Polymarket US lists no market in this league, so this agent has "
                "nowhere to trade it.")
    if spec.get("market") == "ou25" and leagues and NO_OU_HISTORY.issuperset(leagues):
        return ("We hold no Over/Under prices for this league, so this rule has never "
                "been tested and running it would trade blind.")
    unread = unreadable_bounds(spec)
    if unread:
        return (f"This rule has a condition this agent cannot read yet ({', '.join(unread)}), "
                "and running it without that condition would trade a different rule.")
    return None


TEAM_LISTS = ("home_team_in", "home_team_not_in", "away_team_in", "away_team_not_in")
RELATIVE_SIDES = ("team", "opponent")


def flat_legs(spec: dict) -> list[dict]:
    """A rule about "the team" (a named club home or away, the favourite at
    whichever end it is) as the two plain rules it stands for: that team at home,
    and that team away. team_* and opp_* bounds become home_* and away_* on each.

    Everything below this line, like the backtest, reads only plain rules, so
    nothing downstream can disagree about who "the team" is. Mirrors flatLegs in
    site/app/lib/backtest.ts."""
    side = spec.get("side")
    if side not in RELATIVE_SIDES and not spec.get("team"):
        return [spec]
    legs = []
    for own, other in (("home", "away"), ("away", "home")):
        leg = {k: v for k, v in spec.items() if k != "team" and not k.startswith(("team_", "opp_"))}
        if side == "team":
            leg["side"] = own
        elif side == "opponent":
            leg["side"] = other
        if spec.get("team"):
            leg[f"{own}_team"] = spec["team"]
        for k, v in spec.items():
            if k.startswith("team_"):
                leg[f"{own}_{k[5:]}"] = v
            elif k.startswith("opp_"):
                leg[f"{other}_{k[4:]}"] = v
        legs.append(leg)
    return legs


def unreadable_bounds(spec: dict) -> list[str]:
    """Bounds this runner does not know, which it would otherwise walk straight
    past and trade a broader rule than the one tested. Happens when the site
    learns a condition before this file does."""
    known = {"odds", *FORM_FILTERS}
    return sorted({k for leg in flat_legs(spec) for k, v in leg.items()
                   if v is not None and k.endswith(("_min", "_max")) and k[:-4] not in known})


def needs_form(spec: dict) -> bool:
    return any(spec.get(f"{f}_min") is not None or spec.get(f"{f}_max") is not None
               for f in FORM_FILTERS)


def needs_sides(spec: dict) -> bool:
    # A form filter names a side: "the home team's last 5" read off the wrong
    # team is a different rule, and not a visibly different one.
    return (spec.get("side") in ("home", "away") or bool(spec.get("fav_status"))
            or bool(spec.get("home_team")) or bool(spec.get("away_team"))
            or any(spec.get(k) for k in TEAM_LISTS) or needs_form(spec))


def _named(team: str | None, names) -> bool:
    """Does `team` score as one of `names`? Alias-aware, same bar as a side."""
    return bool(team) and any(team_score(n, team) >= MIN_SIDE_SCORE for n in names or ())


def team_lists_fail(spec: dict, home: str | None, away: str | None) -> str | None:
    """Operator-written team lists (the Lab UI never produces them). A `_not_in`
    list is how a name that scores as two clubs is kept out: "Sporting Braga"
    scores 1.0 against "Sporting CP", so a big-three rule also names Braga as
    excluded."""
    for side, team in (("home", home), ("away", away)):
        inc, exc = spec.get(f"{side}_team_in"), spec.get(f"{side}_team_not_in")
        if inc and not _named(team, inc):
            return f"{side} team not in list"
        if exc and _named(team, exc):
            return f"{side} team excluded"
    return None


# ── a team's recent games ────────────────────────────────────────────────────

@dataclass(frozen=True)
class TeamForm:
    """What the backtest knows about a team at kick-off (`tf`, db/024 and db/083).

    rest_days       days since its previous league game
    form_pts5       league points in its previous 5
    avg_tg5         total goals a game in its previous 5
    avg_gf5/ga5     goals it scored / conceded a game in its previous 5
    venue_pts5      points in its previous 5 at this end: home if it is at home
                    today, away if it is away
    last_gd         its goal difference in its previous game
    *_run           games in a row before this one, up to RUN_CAP: won, without
                    defeat, lost, without a win

    Each is None where a NULL is in the backtest: 5 games or nothing, and a run
    the history ends inside of is not a run we can count."""
    rest_days: int | None = None
    form_pts5: int | None = None
    avg_tg5: float | None = None
    avg_gf5: float | None = None
    avg_ga5: float | None = None
    venue_pts5: int | None = None
    last_gd: int | None = None
    win_run: int | None = None
    unbeaten_run: int | None = None
    loss_run: int | None = None
    winless_run: int | None = None


def _pts(g) -> int:
    return 3 if g.goals_for > g.goals_against else 1 if g.goals_for == g.goals_against else 0


def _run(newest_first: list, counts) -> int | None:
    """Games in a row, newest first, that `counts` accepts, up to RUN_CAP. None
    when the history ends first: the run may be longer than we can see."""
    for i, g in enumerate(newest_first[:RUN_CAP]):
        if not counts(g):
            return i
    return RUN_CAP if len(newest_first) >= RUN_CAP else None


def form_of(games: list, kickoff: datetime, at_home: bool | None = None) -> TeamForm:
    """The backtest's definitions, over a team's finished games. Pure.

    Only games BEFORE this kick-off count, however the feed sorts them or
    whatever it has added since: a game being read after it started must not
    appear in its own history. `at_home` is where the team plays today, for the
    one figure that depends on it."""
    prev = sorted((g for g in games if g.kickoff < kickoff), key=lambda g: g.kickoff)
    if not prev:
        return TeamForm()
    # Calendar days, as `kickoff_utc::date - LAG(kickoff_utc::date)`.
    rest = (kickoff.astimezone(timezone.utc).date()
            - prev[-1].kickoff.astimezone(timezone.utc).date()).days
    newest = prev[::-1]
    known = dict(
        rest_days=rest,
        last_gd=prev[-1].goals_for - prev[-1].goals_against,
        win_run=_run(newest, lambda g: _pts(g) == 3),
        unbeaten_run=_run(newest, lambda g: _pts(g) > 0),
        loss_run=_run(newest, lambda g: _pts(g) == 0),
        winless_run=_run(newest, lambda g: _pts(g) < 3),
    )
    last5 = prev[-5:]
    if len(last5) < 5:
        return TeamForm(**known)
    venue = [g for g in prev if g.home is at_home][-5:] if at_home is not None else []
    return TeamForm(
        **known,
        form_pts5=sum(_pts(g) for g in last5),
        avg_tg5=round(sum(g.goals_for + g.goals_against for g in last5) / 5, 3),
        avg_gf5=round(sum(g.goals_for for g in last5) / 5, 3),
        avg_ga5=round(sum(g.goals_against for g in last5) / 5, 3),
        venue_pts5=sum(_pts(g) for g in venue) if len(venue) == 5 else None,
    )


def form_verdict(spec: dict, home: TeamForm | None, away: TeamForm | None) -> str | None:
    """None when both teams' form fits the spec; else which bound failed. An
    unknown value fails its bound, the way a NULL fails a WHERE clause in the
    backtest: "we could not read it" is never "it qualifies"."""
    for side, form in (("home", home), ("away", away)):
        for name in TEAM_FIGURES:
            lo, hi = spec.get(f"{side}_{name}_min"), spec.get(f"{side}_{name}_max")
            if lo is None and hi is None:
                continue
            value = getattr(form, name) if form else None
            if value is None:
                return f"{side} {name} unknown"
            if lo is not None and value < lo:
                return f"{side} {name} {value} < {lo}"
            if hi is not None and value > hi:
                return f"{side} {name} {value} > {hi}"
    return None


def team_history(code: str, team_id: str, kickoff: datetime, get=espn_stats.team_games) -> list | None:
    """A team's league games, reaching into last season only until the first
    RUN_CAP rounds or so have been played: form_of wants that many, and 5 at each
    end. None when ESPN did not answer: a partial history would read as a real,
    and wrong, number."""
    games = get(code, team_id)
    if games is None:
        return None
    prev = [g for g in games if g.kickoff < kickoff]
    if len(prev) >= RUN_CAP and all(sum(1 for g in prev if g.home is end) >= 5 for end in (True, False)):
        return games
    this_season = kickoff.year if kickoff.month >= 7 or code in CALENDAR_YEAR_ESPN else kickoff.year - 1
    earlier = get(code, team_id, this_season - 1)
    if earlier is None:
        return None
    # [] is a club promoted this summer: its last season is in another league,
    # so it has no 5 here and a form rule simply does not fire on it yet.
    # By kick-off, because a feed that has not rolled over yet answers "current"
    # with the same season, and a game counted twice is a wrong number.
    return sorted({g.kickoff: g for g in earlier + games}.values(), key=lambda g: g.kickoff)


# ── reading a Polymarket event ───────────────────────────────────────────────

def competition_code(event: dict) -> str | None:
    """The one Lab league this event belongs to: its series slug on Polymarket
    US (pm_us.lab_code), or None for a league the Lab does not hold."""
    return event.get("lab_code") or pm_us.lab_code(event)


def is_full_match_event(title: str) -> bool:
    """The main fixture event, or its "More Markets" sibling.

    polymarket.com split one fixture across sibling events — "A vs. B - Halftime
    Result", "- Exact Score". Polymarket US keeps every market of a fixture on
    one event, but a title with a suffix is still never read as the match."""
    m = re.search(r"\s+-\s+(.+)$", title or "")
    return m is None or m.group(1).strip().lower() == "more markets"


def teams_from_title(title: str) -> tuple[str, str] | None:
    clean = re.sub(r"\s+-\s+.*$", "", title or "").strip()
    m = _TITLE_RE.match(clean)
    return (m.group(1).strip(), m.group(2).strip()) if m else None


def kickoff_of(event: dict) -> datetime | None:
    raw = event.get("startTime") or event.get("startDate") or next(
        (m.get("gameStartTime") for m in event.get("markets") or [] if m.get("gameStartTime")), None)
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00").replace(" ", "T"))
    except ValueError:
        return None


def parse_markets(event: dict) -> dict:
    """The markets a Lab spec can buy: the three 1X2 legs and O/U 2.5, as
    {"win": {team: leg}, "draw": leg, "ou25": {"over": leg, "under": leg}} with
    leg = {slug, side, question, outcome, team, mid}. Families from
    `sportsMarketType` and sides from the market's long/short, never from text
    or order: pm_us.parse_markets."""
    return pm_us.parse_markets(event)


def orientation(pm_home: str, pm_away: str, fixtures: list) -> tuple[str | None, object | None]:
    """'same' when Polymarket's first team is the real home side, 'swapped' when
    it is the away side, None when ESPN cannot say — a missing fixture, or names
    that fit both ways."""
    f = espn_stats.match_fixture(pm_home, pm_away, fixtures)
    if f is None:
        return None, None
    same = team_score(pm_home, f.home) >= MIN_SIDE_SCORE and team_score(pm_away, f.away) >= MIN_SIDE_SCORE
    swap = team_score(pm_home, f.away) >= MIN_SIDE_SCORE and team_score(pm_away, f.home) >= MIN_SIDE_SCORE
    if same and not swap:
        return "same", f
    if swap and not same:
        return "swapped", f
    return None, f


@dataclass
class EventView:
    code: str
    title: str
    kickoff: datetime
    markets: dict
    home: str | None = None          # the REAL home side, once ESPN confirmed it
    away: str | None = None
    espn: object | None = None       # ESPN's fixture, with its team ids


def _leg_for(team: str, legs: dict) -> dict | None:
    """The win leg whose question names `team` — alias-aware, and None on a tie."""
    scored = sorted(((team_score(name, team), leg) for name, leg in legs.items()),
                    key=lambda x: -x[0])
    if not scored or scored[0][0] < MIN_SIDE_SCORE:
        return None
    if len(scored) > 1 and abs(scored[0][0] - scored[1][0]) < 1e-9:
        return None
    return scored[0][1]


def pick(spec: dict, ev: EventView) -> tuple[dict | None, str, str]:
    """(leg to buy, outcome label, reason). The leg is None when the fixture does
    not fit; the reason says which condition failed, for --dry-run."""
    leagues = spec.get("leagues") or LAB_CODES
    if ev.code not in leagues:
        return None, "", "league"
    if spec.get("market") == "ou25" and ev.code in NO_OU_HISTORY:
        return None, "", "no Over/Under history in this league"
    start = spec.get("season_start")
    if start is not None and start > CURRENT_SEASON:
        return None, "", "season"
    if needs_sides(spec) and ev.home is None:
        return None, "", "home/away not confirmed by ESPN"
    if spec.get("home_team") and team_score(spec["home_team"], ev.home) < MIN_SIDE_SCORE:
        return None, "", "home team"
    if spec.get("away_team") and team_score(spec["away_team"], ev.away) < MIN_SIDE_SCORE:
        return None, "", "away team"
    bad = team_lists_fail(spec, ev.home, ev.away)
    if bad:
        return None, "", bad

    side = spec.get("side")
    if spec.get("market") == "ou25":
        ou = ev.markets.get("ou25")
        if not ou or side not in ("over", "under"):
            return None, "", "no O/U 2.5"
        return ou[side], f"{'Over' if side == 'over' else 'Under'} 2.5 — {ev.title}", "ok"

    if spec.get("market") != "1x2":
        return None, "", "market"
    if side == "draw":
        leg = ev.markets.get("draw")
        return (leg, f"Draw — {ev.title}", "ok") if leg else (None, "", "no draw leg")
    if side not in ("home", "away"):
        return None, "", "side"

    team, other = (ev.home, ev.away) if side == "home" else (ev.away, ev.home)
    leg = _leg_for(team, ev.markets.get("win") or {})
    if leg is None:
        return None, "", "no leg for the backed team"
    fav = spec.get("fav_status")
    if fav:
        opp = _leg_for(other, ev.markets.get("win") or {})
        if opp is None or leg.get("mid") is None or opp.get("mid") is None:
            return None, "", "favourite unknown"
        is_fav = leg["mid"] > opp["mid"]
        if (fav == "favorite") != is_fav:
            return None, "", "favourite filter"
    return leg, f"{team} to win — {ev.title}", "ok"


# ── the decision log (db/087) ────────────────────────────────────────────────
#
# What the agent looked at and decided, entered or skipped, so that what it
# passed over can be priced afterwards: where the market closed, and whether it
# won. Step 1 of agents that review their own record.

# pick() reasons that mean "not this agent's fixture": another league, another
# market, a named club that is not playing. Not decisions, so not logged.
OUT_OF_UNIVERSE = frozenset({
    "league", "no Over/Under history in this league", "season", "market", "side",
    "home team", "away team",
})
STAGE_RANK = {"rule": 0, "form": 1, "book": 2, "entered": 3}


def is_decision(spec: dict, ev: EventView, why: str) -> bool:
    """Is a miss with this reason a decision the agent made about a fixture in
    its own universe? Pure."""
    if why in OUT_OF_UNIVERSE or why.endswith(("not in list", "excluded")):
        return False
    if why == "home/away not confirmed by ESPN":
        # A rule on named clubs: a decision only when one of them is playing,
        # or every unconfirmed fixture in the league would be logged against it.
        names = [n for n in (spec.get("home_team"), spec.get("away_team"),
                             *(spec.get("home_team_in") or ()), *(spec.get("away_team_in") or ()))
                 if n]
        if names:
            return any(_named(t, names) for t in teams_from_title(ev.title) or ())
    return True


def would_buy(spec: dict, ev: EventView) -> tuple[dict | None, str]:
    """(leg, label) the rule backs on this fixture, ignoring the conditions that
    can still fail (favourite, odds, form, the book), or (None, '') when no leg
    can be named. For logging a skip, never for buying: pick() decides that."""
    side = spec.get("side")
    if spec.get("market") == "ou25":
        leg = (ev.markets.get("ou25") or {}).get(side) if side in ("over", "under") else None
        return (leg, f"{side.capitalize()} 2.5 — {ev.title}") if leg else (None, "")
    if side == "draw":
        leg = ev.markets.get("draw")
        return (leg, f"Draw — {ev.title}") if leg else (None, "")
    if side in ("home", "away"):
        team = ev.home if side == "home" else ev.away
        leg = _leg_for(team, ev.markets.get("win") or {}) if team else None
        return (leg, f"{team} to win — {ev.title}") if leg else (None, "")
    return None, ""


def fixture_title(title: str) -> str:
    """The fixture a title belongs to: "A vs. B - More Markets" is A vs. B."""
    return re.sub(r"\s+-\s+more markets\s*$", "", title or "", flags=re.I).strip()


def decision_row(strategy_id: int, spec: dict, ev: EventView, stage: str, reason: str,
                 now: datetime, leg: dict | None = None, label: str = "",
                 book: dict | None = None, forms: tuple | None = None,
                 trade_id: int | None = None, variant_id: int | None = None) -> dict:
    form = None
    if forms is not None:
        form = {side: (asdict(f) if f else None) for side, f in zip(("home", "away"), forms)}
    return {
        "strategy_id": strategy_id, "variant_id": variant_id, "venue": VENUE,
        "event_title": fixture_title(ev.title), "kickoff": ev.kickoff,
        "leg_side": str(spec.get("side") or ""), "competition": ev.code,
        "home": ev.home, "away": ev.away, "outcome": label or None,
        "market_slug": (leg or {}).get("slug"), "side": (leg or {}).get("side"),
        "stage": stage, "reason": reason[:200],
        "minutes_to_ko": round((ev.kickoff - now).total_seconds() / 60, 1),
        "gamma_mid": (leg or {}).get("mid"),
        "bid": (book or {}).get("best_bid"), "ask": (book or {}).get("best_ask"),
        "ask_depth_usd": (book or {}).get("ask_depth_usd"),
        "form": form, "paper_trade_id": trade_id,
    }


def merge_decisions(rows: list[dict]) -> list[dict]:
    """One row per key, the furthest stage winning. A fixture can be seen twice
    in a cycle (its "More Markets" sibling), and one INSERT … ON CONFLICT may not
    touch a row twice. Pure."""
    best: dict[tuple, dict] = {}
    for r in rows:
        k = (r["strategy_id"], r.get("variant_id"), r.get("venue"), r["event_title"], r["kickoff"],
             r["leg_side"])
        if k not in best or STAGE_RANK[r["stage"]] > STAGE_RANK[best[k]["stage"]]:
            best[k] = r
    return list(best.values())


# `gamma_mid` keeps its name (db/087) and holds the board's mid on Polymarket US.
DECISION_COLS = ("strategy_id", "variant_id", "venue", "event_title", "kickoff", "leg_side",
                 "competition", "home", "away", "outcome", "market_slug", "side", "stage", "reason",
                 "minutes_to_ko", "gamma_mid", "bid", "ask", "ask_depth_usd", "form",
                 "paper_trade_id")


def write_decisions(conn, rows: list[dict]) -> int:
    """Upsert the cycle's decisions in one transaction. A row that entered is
    never overwritten. Returns how many were sent."""
    rows = merge_decisions(rows)
    if not rows:
        return 0
    values = [tuple(json.dumps(r[c]) if c == "form" and r[c] is not None else r[c]
                    for c in DECISION_COLS) for r in rows]
    with db_txn.atomic(conn):
        with conn.cursor() as cur:
            psycopg2.extras.execute_values(cur, f"""
                INSERT INTO lab_decisions ({", ".join(DECISION_COLS)}) VALUES %s
                ON CONFLICT (strategy_id, variant_id, venue, event_title, kickoff, leg_side) DO UPDATE SET
                    last_seen_at = now(), looks = lab_decisions.looks + 1,
                    home = coalesce(EXCLUDED.home, lab_decisions.home),
                    away = coalesce(EXCLUDED.away, lab_decisions.away),
                    outcome = coalesce(EXCLUDED.outcome, lab_decisions.outcome),
                    market_slug = coalesce(EXCLUDED.market_slug, lab_decisions.market_slug),
                    side = coalesce(EXCLUDED.side, lab_decisions.side),
                    stage = EXCLUDED.stage, reason = EXCLUDED.reason,
                    minutes_to_ko = EXCLUDED.minutes_to_ko, gamma_mid = EXCLUDED.gamma_mid,
                    bid = EXCLUDED.bid, ask = EXCLUDED.ask,
                    ask_depth_usd = EXCLUDED.ask_depth_usd,
                    form = coalesce(EXCLUDED.form, lab_decisions.form),
                    paper_trade_id = EXCLUDED.paper_trade_id
                WHERE lab_decisions.stage <> 'entered'""",
                values, template="(" + ", ".join(
                    "%s::jsonb" if c == "form" else "%s" for c in DECISION_COLS) + ")")
    return len(rows)


def book_verdict(book: dict | None, spec: dict) -> str | None:
    """None when the quote is a price this spec may buy at; else why not."""
    if not book:
        return "no two-sided book"
    ask, bid = book.get("best_ask"), book.get("best_bid")
    if ask is None or bid is None or not (MIN_ASK < ask < MAX_ASK):
        return "ask out of range"
    if ask - bid > MAX_SPREAD:
        return f"spread {ask - bid:.2f} > {MAX_SPREAD}"
    if (book.get("ask_depth_usd") or 0) < MIN_ASK_DEPTH_USD:
        return f"ask depth ${book.get('ask_depth_usd') or 0:.0f} < ${MIN_ASK_DEPTH_USD:.0f}"
    odds = 1.0 / ask
    lo, hi = spec.get("odds_min"), spec.get("odds_max")
    if lo is not None and odds < lo:
        return f"odds {odds:.2f} < {lo}"
    if hi is not None and odds > hi:
        return f"odds {odds:.2f} > {hi}"
    return None


# ── the network ──────────────────────────────────────────────────────────────

def fetch_upcoming(now: datetime, minutes: int | None = None) -> list[dict]:
    """Polymarket US soccer events of the Lab's leagues kicking off inside the
    entry window, not yet started, each with all its markets (pm_us.upcoming).

    A league at a time: Polymarket US files every fixture under its league's
    series, so there is no 863-event board to page through and nothing to guess
    from tags. A gateway that did not answer is logged and gives no fixtures
    this cycle; the next cycle is five minutes away."""
    horizon = now + timedelta(minutes=minutes or ENTRY_WINDOW_MIN)
    events = pm_us.upcoming(now, horizon)
    if events is None:
        log.warning("[lab_runner] Polymarket US gateway did not answer: no fixtures this cycle")
        return []
    return events


def fetch_book(leg: dict) -> dict | None:
    """The executable book for the side of the market a leg buys."""
    return pm_us.book(leg["slug"], leg["side"])


def fee_now(now: datetime | None = None) -> float:
    """The API taker fee coefficient a trade placed now pays (pm_us.fee_rate)."""
    return pm_us.fee_rate(now)


def entry_odds_net(ask: float, rate: float) -> float:
    """Decimal odds a 1u stake actually buys at `ask` once the taker fee is paid:
    1u buys 1 / cost_per_share contracts, each paying 1 if it wins."""
    return 1.0 / pm_us.cost_per_share(ask, rate)


def _clob_winner(condition_id: str) -> dict[str, bool] | None:
    """{token_id: won} once the market has a winner, else None."""
    try:
        d = requests.get(f"{CLOB}/markets/{condition_id}", timeout=10).json()
    except Exception:                                   # noqa: BLE001
        return None
    toks = d.get("tokens") or []
    if not toks or not any(t.get("winner") for t in toks):
        return None
    return {str(t.get("token_id")): bool(t.get("winner")) for t in toks}


# ── the database ─────────────────────────────────────────────────────────────

def _conn():
    return db_txn.connect(DATABASE_URL)


def running_strategies(conn) -> list[dict]:
    """Running Lab specs. Any that cannot run live is paused here, with the
    reason written where its owner will see it."""
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        # Live rules (spec.kind='inplay') run on the pressure poll, in
        # lab_inplay_runner.py — this runner would read them as a pre-match
        # spec with no market and pause them.
        cur.execute("""SELECT id, name, theory, spec FROM strategies
                        WHERE source = 'lab' AND run_status = 'running' AND retired_at IS NULL
                          AND coalesce(spec->>'kind', '') <> 'inplay'""")
        rows = [dict(r) for r in cur.fetchall()]
    ok = []
    for r in rows:
        spec = r["spec"] if isinstance(r["spec"], dict) else json.loads(r["spec"] or "{}")
        r["spec"] = spec
        why = run_blocker(spec)
        if why:
            with conn.cursor() as cur:
                cur.execute("""UPDATE strategies SET run_status = 'paused', run_blocker = %s
                                WHERE id = %s""", (why, r["id"]))
            log.info(f"[lab_runner] paused #{r['id']}: {why}")
            continue
        ok.append(r)
    return ok


def already_in(conn, strategy_id: int, slugs: list[str]) -> bool:
    """Has this agent already bought any market of this fixture on Polymarket US?"""
    if not slugs:
        return False
    with conn.cursor() as cur:
        cur.execute("""SELECT 1 FROM paper_trades pt JOIN pm_markets pm ON pm.id = pt.market_id
                        WHERE pt.strategy_id = %s AND pm.platform = %s
                          AND pm.external_id = ANY(%s) LIMIT 1""", (strategy_id, VENUE, slugs))
        return cur.fetchone() is not None


def write_trade(conn, strat: dict, ev: EventView, leg: dict, label: str, book: dict,
                now: datetime | None = None) -> int:
    """One paper trade on Polymarket US. `entry_price` is the ask paid a
    contract; `entry_odds` is what the stake bought net of the taker fee, so
    settle's payout (stake × entry_odds) is net of it too."""
    ask = float(book["best_ask"])
    rate = fee_now(now)
    odds = entry_odds_net(ask, rate)
    meta = {"event_title": ev.title, "competition": ev.code, "slug": leg["slug"],
            "side": leg["side"], "outcome": leg["outcome"], "home": ev.home, "away": ev.away}
    reasoning = (
        f"Lab agent — \"{(strat.get('theory') or strat['name'])[:200]}\". {label}, "
        f"{ev.code}, kick-off {ev.kickoff:%Y-%m-%d %H:%M}Z. Bought on Polymarket US at the "
        f"ask {ask:.3f}, bid {book['best_bid']:.3f}, ask depth ${book['ask_depth_usd']:.0f}; "
        f"API taker fee {rate:g} x p(1-p), so {odds:.2f} net. 1u flat, PAPER."
    )
    with db_txn.atomic(conn):
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO pm_markets (platform, external_id, title, market_type,
                                        resolution_time, status, raw_metadata, ingested_at)
                VALUES (%s, %s, %s, %s, %s, 'active', %s::jsonb, now())
                ON CONFLICT (platform, external_id) DO UPDATE
                   SET title = EXCLUDED.title, resolution_time = EXCLUDED.resolution_time
                RETURNING id""",
                (VENUE, leg["slug"], leg["question"] or label,
                 "over_under" if "2.5" in label else "1x2", ev.kickoff, json.dumps(meta)))
            market_id = cur.fetchone()[0]
            cur.execute("""
                INSERT INTO paper_trades (strategy_id, market_id, outcome, entry_price, entry_odds,
                                          stake_units, reasoning, pm_live, placed_at,
                                          venue, fee_rate, pm_side)
                VALUES (%s, %s, %s, %s, %s, %s, %s, false, now(), %s, %s, %s) RETURNING id""",
                (strat["id"], market_id, label, ask, round(odds, 4), STAKE_UNITS,
                 reasoning, VENUE, rate, leg["side"]))
            return cur.fetchone()[0]


# ── the cycle ────────────────────────────────────────────────────────────────

def espn_around(code: str, kickoff: datetime, cache: dict) -> list:
    """ESPN's fixtures around a kick-off. Asked by date because the plain scoreboard
    is one match day, and for two dates because ESPN files a game under the US day:
    an evening kick-off in the Americas, or J1 at 05:00 UTC, is under the day before."""
    out: list = []
    for when in (kickoff, kickoff - timedelta(days=1)):
        day = f"{when:%Y%m%d}"
        if (code, day) not in cache:
            cache[(code, day)] = espn_stats.fetch_league(ESPN_CODE[code], dates=day)
        out += cache[(code, day)] or []
    return out


def forms_for(ev: EventView, cache: dict) -> tuple[TeamForm | None, TeamForm | None]:
    """(home, away) form for this fixture, each read once per cycle. None for a
    team ESPN gave no id or history for, which fails the rule (form_verdict)."""
    def one(team_id: str, at_home: bool) -> TeamForm | None:
        key = (ev.code, team_id, ev.kickoff)
        if key not in cache:
            games = team_history(ESPN_CODE[ev.code], team_id, ev.kickoff) if team_id else None
            cache[key] = None if games is None else form_of(games, ev.kickoff, at_home)
        return cache[key]
    fx = ev.espn
    if fx is None:
        return None, None
    return one(getattr(fx, "home_id", ""), True), one(getattr(fx, "away_id", ""), False)


# ── shadow variants (db/088) ─────────────────────────────────────────────────
#
# A variant is an agent's spec with one change, run beside it in the same cycle
# on the same fixtures at the same prices. It never writes paper_trades: what it
# would have done is a decision row with its variant_id, priced by settle like
# any other. The agent's own trading does not change in any way.

MAX_VARIANT_WINDOW = 1440      # a variant may enter up to a day before kick-off


def variant_window(spec: dict) -> int:
    """Minutes before kick-off a variant may enter. `enter_minutes_before` is a
    variant-only key: an agent built on Create entered at the close in its
    backtest, so its own window stays ENTRY_WINDOW_MIN whatever its spec says."""
    w = spec.get("enter_minutes_before")
    return int(w) if isinstance(w, (int, float)) and 5 <= w <= MAX_VARIANT_WINDOW else ENTRY_WINDOW_MIN


def variant_blocker(spec: dict) -> str | None:
    """Why this variant cannot run, or None. The agent's own rules, plus a sane
    entry window."""
    why = run_blocker(spec)
    if why:
        return why
    w = spec.get("enter_minutes_before")
    if w is not None and not (isinstance(w, (int, float)) and 5 <= w <= MAX_VARIANT_WINDOW):
        return f"enter_minutes_before must be 5 to {MAX_VARIANT_WINDOW}"
    return None


def running_variants(conn, strategies: list[dict]) -> list[dict]:
    """Running variants of the running agents. A variant of a paused agent does
    not run: its owner stopped the idea. One that cannot run is marked blocked."""
    ids = [s["id"] for s in strategies if s.get("id")]
    if not ids:
        return []
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""SELECT id, strategy_id, spec FROM lab_variants
                        WHERE status = 'running' AND strategy_id = ANY(%s) ORDER BY id""", (ids,))
        rows = [dict(r) for r in cur.fetchall()]
    ok = []
    for r in rows:
        spec = r["spec"] if isinstance(r["spec"], dict) else json.loads(r["spec"] or "{}")
        why = variant_blocker(spec)
        if why:
            with conn.cursor() as cur:
                cur.execute("""UPDATE lab_variants SET status = 'blocked', blocker = %s, stopped_at = now()
                                WHERE id = %s""", (why, r["id"]))
            log.info(f"[lab_runner] blocked variant v{r['id']}: {why}")
            continue
        ok.append({"id": r["strategy_id"], "variant_id": r["id"], "spec": spec})
    return ok


def variants_entered(conn, now: datetime) -> set[tuple]:
    """(variant_id, fixture, kick-off) a variant already 'entered', for fixtures
    still ahead. One shadow entry per fixture, like the agent's one trade."""
    with conn.cursor() as cur:
        cur.execute("""SELECT variant_id, event_title, kickoff FROM lab_decisions
                        WHERE variant_id IS NOT NULL AND stage = 'entered' AND kickoff > %s""", (now,))
        return {tuple(r) for r in cur.fetchall()}


def run_once(dry_run: bool = False, adhoc_spec: dict | None = None) -> int:
    conn = None
    variants: list[dict] = []
    if adhoc_spec is not None:
        # --spec: hold a spec against today's boards without a saved agent.
        # Always a dry run — an ad-hoc spec has no strategy row to trade under,
        # and so no need of the database.
        why = run_blocker(adhoc_spec)
        if why:
            log.info(f"[lab_runner] ad-hoc spec would be paused: {why}")
            return 0
        strategies = [{"id": 0, "name": "ad-hoc", "theory": None, "spec": adhoc_spec}]
        dry_run = True
    else:
        conn = _conn()
        strategies = running_strategies(conn)
        try:
            variants = running_variants(conn, strategies)
        except psycopg2.Error as exc:     # shadows are never worth an agent's cycle
            log.warning(f"[lab_runner] variants not loaded: {exc}")
    if not strategies:
        log.info("[lab_runner] no running Lab agents")
        return 0

    now = datetime.now(timezone.utc)
    shadow_done: set[tuple] = set()
    if variants:
        try:
            shadow_done = variants_entered(conn, now)
        except psycopg2.Error as exc:
            log.warning(f"[lab_runner] variants' entries not read, variants skip this cycle: {exc}")
            variants = []
    # Each arm: the agent itself (variant_id None, ENTRY_WINDOW_MIN) or a variant.
    arms = ([{"strat": s, "variant_id": None, "spec": s["spec"], "window": ENTRY_WINDOW_MIN}
             for s in strategies]
            + [{"strat": v, "variant_id": v["variant_id"], "spec": v["spec"],
                "window": variant_window(v["spec"])} for v in variants])
    events = fetch_upcoming(now, max(a["window"] for a in arms))
    espn_cache: dict[tuple, list] = {}
    form_cache: dict[tuple, TeamForm | None] = {}
    books: dict[tuple, dict | None] = {}
    entered = considered = shadowed = 0
    decisions: list[dict] = []
    for raw in events:
        if not is_full_match_event(raw.get("title") or ""):
            continue
        code = competition_code(raw)
        teams = teams_from_title(raw.get("title") or "")
        kickoff = kickoff_of(raw)
        if kickoff is None or not code or not teams:
            continue
        to_ko = (kickoff - now).total_seconds() / 60
        live = [a for a in arms if to_ko <= a["window"]]
        if not live:
            continue
        # The listing carries the 1X2 only; Over/Under lives on the full event,
        # one request a fixture, asked only when a rule here wants it.
        if raw.get("slug") and any(leg.get("market") == "ou25"
                                   for a in live for leg in flat_legs(a["spec"])):
            full = pm_us.event(raw["slug"])
            if full:
                raw = {**full, "lab_code": code}
        ev = EventView(code=code, title=raw.get("title") or "", kickoff=kickoff,
                       markets=parse_markets(raw))
        if any(needs_sides(leg) for a in live for leg in flat_legs(a["spec"])) and code in ESPN_CODE:
            orient, fixture = orientation(teams[0], teams[1], espn_around(code, ev.kickoff, espn_cache))
            if orient == "same":
                ev.home, ev.away = teams
            elif orient == "swapped":
                ev.away, ev.home = teams
            if orient:
                ev.espn = fixture

        for arm, spec in ((a, one) for a in live for one in flat_legs(a["spec"])):
            strat, vid = arm["strat"], arm["variant_id"]
            tag = f"#{strat['id']}" + (f" v{vid}" if vid else "")

            def note(stage, reason, leg=None, label="", book=None, forms=None, tid=None):
                decisions.append(decision_row(strat["id"], spec, ev, stage, reason, now, leg,
                                              label, book, forms, tid, variant_id=vid))
            leg, label, why = pick(spec, ev)
            if leg is None:
                if is_decision(spec, ev, why):
                    seen, seen_label = would_buy(spec, ev)
                    note("rule", why, seen, seen_label)
                continue
            if vid is None:
                considered += 1
                slugs = sorted({x["slug"] for x in (
                    list((ev.markets.get("win") or {}).values())
                    + [ev.markets.get("draw")]
                    + list((ev.markets.get("ou25") or {}).values())) if x and x.get("slug")})
                if conn is not None and already_in(conn, strat["id"], slugs):
                    continue
            elif (vid, fixture_title(ev.title), ev.kickoff) in shadow_done:
                continue
            # Last of the free checks, so a rule on a team's form costs ESPN
            # requests only on fixtures that fit everything else.
            forms = None
            if needs_form(spec):
                forms = forms_for(ev, form_cache)
                bad = form_verdict(spec, *forms)
                if bad:
                    log.info(f"[lab_runner] {tag} {label}: skip — {bad}")
                    note("form", bad, leg, label, forms=forms)
                    continue
            key = (leg["slug"], leg["side"])
            if key not in books:
                books[key] = fetch_book(leg)
            book = books[key]
            bad = book_verdict(book, spec)
            if bad:
                log.info(f"[lab_runner] {tag} {label}: skip — {bad}")
                note("book", bad, leg, label, book, forms)
                continue
            if vid is not None:
                # In shadow: what the variant would have bought, and nothing else.
                shadow_done.add((vid, fixture_title(ev.title), ev.kickoff))
                shadowed += 1
                note("entered", "entered", leg, label, book, forms)
                log.info(f"[lab_runner] {tag} SHADOW {label} at {book['best_ask']:.3f}")
                continue
            if dry_run:
                log.info(f"[lab_runner] DRY {tag} would buy {label} at {book['best_ask']:.3f}")
                continue
            tid = write_trade(conn, strat, ev, leg, label, book)
            entered += 1
            note("entered", "entered", leg, label, book, forms, tid)
            log.info(f"[lab_runner] {tag} ENTERED pt#{tid} {label} at {book['best_ask']:.3f}")

    logged = 0
    if conn is not None and not dry_run:
        # After every trade is written: a stalled database may lose the log,
        # never a trade. The agents' rows and the variants' go separately, so a
        # variant row the database refuses cannot take the agents' log with it.
        for rows, what in (([d for d in decisions if d["variant_id"] is None], "decision log"),
                           ([d for d in decisions if d["variant_id"] is not None], "variant log")):
            try:
                logged += write_decisions(conn, rows)
            except psycopg2.Error as exc:
                log.warning(f"[lab_runner] {what} not written: {exc}")
    log.info(f"[lab_runner] {len(strategies)} running · {len(variants)} variants · "
             f"{len(events)} fixtures in the window · {considered} fits · {entered} entered · "
             f"{shadowed} shadow · {len(merge_decisions(decisions))} decisions"
             f"{'' if logged or not decisions else ' (not written)'}")
    return entered


def settle() -> int:
    """Settle the Lab agents' finished trades on whichever venue they were
    placed: Polymarket US by the bought SIDE of the market's settlement, and
    the polymarket.com trades from before 2026-11-30 by their CLOB token."""
    conn = _conn()
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT pt.id, pt.pm_token_id, pt.pm_side, pt.stake_units, pt.entry_odds,
                   pm.external_id, pm.platform
              FROM paper_trades pt
              JOIN strategies s ON s.id = pt.strategy_id
              JOIN pm_markets pm ON pm.id = pt.market_id
             WHERE s.source = 'lab' AND pt.result IS NULL
               AND pm.resolution_time < now() - interval '2 hours'""")
        pending = [dict(r) for r in cur.fetchall()]
    # Every network call first, no transaction open (db_txn.py).
    us = [p for p in pending if p["platform"] == VENUE]
    com = [p for p in pending if p["platform"] != VENUE]
    settlements = {slug: pm_us.settlement(slug) for slug in {p["external_id"] for p in us}}
    winners = {cid: _clob_winner(cid) for cid in {p["external_id"] for p in com}}
    results: list[tuple[int, bool]] = []
    for p in us:
        won = pm_us.won(settlements.get(p["external_id"]), p["pm_side"] or "long")
        if won is not None:
            results.append((p["id"], won))
    for p in com:
        w = winners.get(p["external_id"])
        if w and p["pm_token_id"] in w:
            results.append((p["id"], w[p["pm_token_id"]]))
    for trade_id, won in results:
        with conn.cursor() as cur:
            cur.execute("""UPDATE paper_trades
                              SET result = %s,
                                  payout_units = CASE WHEN %s THEN stake_units * entry_odds ELSE 0 END,
                                  resolved_at = now()
                            WHERE id = %s AND result IS NULL""",
                        ("won" if won else "lost", won, trade_id))
    log.info(f"[lab_runner] settled {len(results)} of {len(pending)} finished trades "
             f"({len(us)} on Polymarket US, {len(com)} on polymarket.com)")
    try:
        fill_closes(conn)
        fill_closes_us(conn)
        fill_decision_results(conn, winners)
        fill_decision_results_us(conn, settlements)
    except psycopg2.Error as exc:
        log.warning(f"[lab_runner] closes / decision results not written: {exc}")
    return len(results)


CLOSE_BATCH = 400              # tokens / markets asked for a close per settle run
RESULT_BATCH = 300             # markets asked for a winner per settle run
NO_CLOSE_AFTER_H = 6           # tries this long after kick-off, then gives up
HISTORY_DAYS_US = 1            # Polymarket US custom ranges are for windows inside a day


def fill_closes(conn, get_close=pm_close.close_from_history) -> int:
    """polymarket.com's price at kick-off, for the decision rows and trades placed
    there before 2026-11-30 (token_id set). Polymarket US is fill_closes_us.

    The last 1-minute point at or before kick-off, at most 5 minutes old and
    never 0 or 1 (pm_close). Only within 7 days: past that the series can come
    back as the result. A token with no point NO_CLOSE_AFTER_H hours after
    kick-off is marked 'none' so it is not asked again every half hour.
    Network first, writes after (db_txn)."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT token_id, kickoff FROM lab_decisions
             WHERE close_source IS NULL AND token_id IS NOT NULL
               AND kickoff < now() - make_interval(mins => %(lag)s)
               AND kickoff > now() - make_interval(days => %(days)s)
            UNION
            SELECT pt.pm_token_id, pm.resolution_time FROM paper_trades pt
              JOIN strategies s ON s.id = pt.strategy_id
              JOIN pm_markets pm ON pm.id = pt.market_id
             WHERE s.source = 'lab' AND pt.pm_closing_price IS NULL AND pt.pm_token_id IS NOT NULL
               AND pm.resolution_time < now() - make_interval(mins => %(lag)s)
               AND pm.resolution_time > now() - make_interval(days => %(days)s)
             ORDER BY 2 LIMIT %(n)s""",
                    {"lag": pm_close.SETTLE_LAG_MIN, "days": pm_close.HISTORY_DAYS, "n": CLOSE_BATCH})
        todo = cur.fetchall()
    if not todo:
        return 0
    session = requests.Session()
    found, gave_up = [], []
    now = datetime.now(timezone.utc)
    for token, kickoff in todo:
        hit = get_close(token, int(kickoff.timestamp()), session=session)
        if hit is not None:
            found.append((token, kickoff, datetime.fromtimestamp(hit[0], timezone.utc), hit[1]))
        elif now - kickoff > timedelta(hours=NO_CLOSE_AFTER_H):
            gave_up.append((token, kickoff))
    with db_txn.atomic(conn):
        with conn.cursor() as cur:
            for token, kickoff, at, price in found:
                cur.execute("""UPDATE lab_decisions SET close_price = %s, close_at = %s,
                                      close_source = 'prices_history_1m'
                                WHERE token_id = %s AND kickoff = %s AND close_source IS NULL""",
                            (round(price, 4), at, token, kickoff))
                # The agents' own trades: same close, and the CLV it gives,
                # on the same basis as the every-game agents (pm_close).
                cur.execute("""UPDATE paper_trades pt
                                  SET pm_closing_price = %s, pm_closing_at = %s,
                                      pm_clv = round(%s::numeric / pt.entry_price - 1, 5),
                                      pm_clv_source = 'prices_history_1m'
                                 FROM strategies s, pm_markets pm
                                WHERE s.id = pt.strategy_id AND pm.id = pt.market_id
                                  AND s.source = 'lab' AND pt.pm_token_id = %s
                                  AND pm.resolution_time = %s AND pt.pm_closing_price IS NULL
                                  AND pt.entry_price > 0""",
                            (round(price, 4), at, price, token, kickoff))
            for token, kickoff in gave_up:
                cur.execute("""UPDATE lab_decisions SET close_source = 'none'
                                WHERE token_id = %s AND kickoff = %s AND close_source IS NULL""",
                            (token, kickoff))
    log.info(f"[lab_runner] closes: {len(found)} found, {len(gave_up)} given up, of {len(todo)} asked")
    return len(found)


def fill_closes_us(conn, get_close=pm_us.close_at) -> int:
    """Polymarket US's price at kick-off for the decision rows and trades placed
    there: the side's mid from the last /price-history point at or before
    kick-off, at most 5 minutes old, never 0 or 1 (pm_us.close_at, pm_close's
    rules). Asked within a day of kick-off; a market with no point
    NO_CLOSE_AFTER_H hours after kick-off is marked 'none'."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT market_slug, coalesce(side, 'long'), kickoff FROM lab_decisions
             WHERE venue = %(venue)s AND close_source IS NULL AND market_slug IS NOT NULL
               AND kickoff < now() - make_interval(mins => %(lag)s)
               AND kickoff > now() - make_interval(days => %(days)s)
            UNION
            SELECT pm.external_id, coalesce(pt.pm_side, 'long'), pm.resolution_time FROM paper_trades pt
              JOIN strategies s ON s.id = pt.strategy_id
              JOIN pm_markets pm ON pm.id = pt.market_id
             WHERE s.source = 'lab' AND pm.platform = %(venue)s AND pt.pm_closing_price IS NULL
               AND pm.resolution_time < now() - make_interval(mins => %(lag)s)
               AND pm.resolution_time > now() - make_interval(days => %(days)s)
             ORDER BY 3 LIMIT %(n)s""",
                    {"venue": VENUE, "lag": pm_close.SETTLE_LAG_MIN, "days": HISTORY_DAYS_US,
                     "n": CLOSE_BATCH})
        todo = cur.fetchall()
    if not todo:
        return 0
    found, gave_up = [], []
    now = datetime.now(timezone.utc)
    for slug, side, kickoff in todo:
        hit = get_close(slug, kickoff, side)
        if hit is not None:
            found.append((slug, side, kickoff, datetime.fromtimestamp(hit[0], timezone.utc), hit[1]))
        elif now - kickoff > timedelta(hours=NO_CLOSE_AFTER_H):
            gave_up.append((slug, side, kickoff))
    with db_txn.atomic(conn):
        with conn.cursor() as cur:
            for slug, side, kickoff, at, price in found:
                cur.execute("""UPDATE lab_decisions SET close_price = %s, close_at = %s,
                                      close_source = 'pmus_history_1m'
                                WHERE venue = %s AND market_slug = %s AND coalesce(side, 'long') = %s
                                  AND kickoff = %s AND close_source IS NULL""",
                            (price, at, VENUE, slug, side, kickoff))
                cur.execute("""UPDATE paper_trades pt
                                  SET pm_closing_price = %s, pm_closing_at = %s,
                                      pm_clv = round(%s::numeric / pt.entry_price - 1, 5),
                                      pm_clv_source = 'pmus_history_1m'
                                 FROM strategies s, pm_markets pm
                                WHERE s.id = pt.strategy_id AND pm.id = pt.market_id
                                  AND s.source = 'lab' AND pm.platform = %s AND pm.external_id = %s
                                  AND coalesce(pt.pm_side, 'long') = %s
                                  AND pm.resolution_time = %s AND pt.pm_closing_price IS NULL
                                  AND pt.entry_price > 0""",
                            (price, at, price, VENUE, slug, side, kickoff))
            for slug, side, kickoff in gave_up:
                cur.execute("""UPDATE lab_decisions SET close_source = 'none'
                                WHERE venue = %s AND market_slug = %s AND coalesce(side, 'long') = %s
                                  AND kickoff = %s AND close_source IS NULL""",
                            (VENUE, slug, side, kickoff))
    log.info(f"[lab_runner] Polymarket US closes: {len(found)} found, {len(gave_up)} given up, "
             f"of {len(todo)} asked")
    return len(found)


def fill_decision_results(conn, known: dict | None = None, get_winner=None) -> int:
    """Did the leg the rule would have bought win? polymarket.com rows (token_id
    set): the CLOB `winner` flag of that token, as the agents' own trades were
    settled; skipped rows included, which is the point. `known` reuses the
    winners settle() already fetched. Polymarket US is fill_decision_results_us."""
    get_winner = get_winner or _clob_winner
    with conn.cursor() as cur:
        cur.execute("""
            SELECT DISTINCT condition_id FROM lab_decisions
             WHERE won IS NULL AND token_id IS NOT NULL AND condition_id IS NOT NULL
               AND kickoff < now() - interval '2 hours'
               AND kickoff > now() - interval '30 days'
             LIMIT %s""", (RESULT_BATCH,))
        cids = [r[0] for r in cur.fetchall()]
    if not cids:
        return 0
    known = known or {}
    winners = {cid: known[cid] if known.get(cid) else get_winner(cid) for cid in cids}
    pairs = [(won, tok, cid) for cid, w in winners.items() if w for tok, won in w.items()]
    if not pairs:
        return 0
    with db_txn.atomic(conn):
        with conn.cursor() as cur:
            psycopg2.extras.execute_values(cur, """
                UPDATE lab_decisions d SET won = v.won, settled_at = now()
                  FROM (VALUES %s) AS v(won, token_id, condition_id)
                 WHERE d.token_id = v.token_id AND d.condition_id = v.condition_id
                   AND d.won IS NULL""", pairs)
            n = cur.rowcount
    log.info(f"[lab_runner] decision results: {n} rows from {sum(1 for w in winners.values() if w)} "
             f"settled markets of {len(cids)} asked")
    return n


def fill_decision_results_us(conn, known: dict | None = None, get_settlement=None) -> int:
    """Did the leg win, for Polymarket US rows: the market's settlement read
    for the side the rule would have bought (pm_us.won). `known` reuses the
    settlements settle() already fetched."""
    get_settlement = get_settlement or pm_us.settlement
    with conn.cursor() as cur:
        cur.execute("""
            SELECT DISTINCT market_slug FROM lab_decisions
             WHERE venue = %s AND won IS NULL AND market_slug IS NOT NULL
               AND kickoff < now() - interval '2 hours'
               AND kickoff > now() - interval '30 days'
             LIMIT %s""", (VENUE, RESULT_BATCH))
        slugs = [r[0] for r in cur.fetchall()]
    if not slugs:
        return 0
    known = known or {}
    settled = {s: known[s] if known.get(s) is not None else get_settlement(s) for s in slugs}
    rows = [(pm_us.won(v, side), slug, side) for slug, v in settled.items() if v in (0.0, 1.0)
            for side in ("long", "short")]
    if not rows:
        return 0
    with db_txn.atomic(conn):
        with conn.cursor() as cur:
            psycopg2.extras.execute_values(cur, """
                UPDATE lab_decisions d SET won = v.won, settled_at = now()
                  FROM (VALUES %s) AS v(won, market_slug, side)
                 WHERE d.venue = '""" + VENUE + """' AND d.market_slug = v.market_slug
                   AND coalesce(d.side, 'long') = v.side AND d.won IS NULL""", rows)
            n = cur.rowcount
    log.info(f"[lab_runner] Polymarket US decision results: {n} rows from "
             f"{sum(1 for v in settled.values() if v in (0.0, 1.0))} settled markets of {len(slugs)} asked")
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--once", action="store_true", help="one entry cycle (the default)")
    ap.add_argument("--dry-run", action="store_true", help="evaluate, write nothing")
    ap.add_argument("--settle", action="store_true", help="settle finished trades")
    ap.add_argument("--spec", help="a Lab spec as JSON, dry-run against today's boards")
    ap.add_argument("--window", type=int, help=f"minutes ahead to consider (default {ENTRY_WINDOW_MIN})")
    args = ap.parse_args()
    # force: late_goals_observer configures the root logger on import, and
    # without it every line here would carry that module's "[late_goals]" tag.
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s",
                        datefmt="%H:%M:%S", force=True)
    if args.window:
        globals().update(ENTRY_WINDOW_MIN=args.window)
    if args.settle:
        settle()
    else:
        run_once(dry_run=args.dry_run, adhoc_spec=json.loads(args.spec) if args.spec else None)


if __name__ == "__main__":
    main()
