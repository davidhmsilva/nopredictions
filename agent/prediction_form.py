"""
Prediction Agent — the form model. Where prediction.py reads a game from its own
prices, this reads it from the teams: how many goals each has scored and let in
lately, at home and away, against whom. It is what Grok did in words ("the
current form of Flick's side", "the Camp Nou") as numbers that can be tested.

THE MODEL
---------
Dixon-Coles over each league's results in `matches`: every team an attack and a
defence strength, one home advantage and one low-score correction per league,
fitted by weighted likelihood with recent games counting more (a game 90 days
old counts half). Fitted on results strictly before the day it predicts, so it
never sees the game it calls. A team with fewer than MIN_GAMES league games in
the last year is not predicted (a promoted club, a new league).

MATCHING A POLYMARKET GAME TO ITS RESULT ROW
--------------------------------------------
fixture_match's rules, never a substring: the two names score against our team
name and its aliases, kick-offs within 6 hours, a tie is no match. The result
row says which side is at home; Polymarket's title order is not trusted.

    backtest: rows = load_results(conn); hit = ResultIndex(rows).match(title, kickoff)
              lam = FormModels(rows).lambdas(*hit, week_of(kickoff))   # title order
    live:     fit = league_fit(conn, league, day_of(kickoff))          # cached for the day
              lam = lambdas_live(fit, espn_home, espn_away)             # home first
"""
from __future__ import annotations

import json
import os
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np

import fixture_match as fx
import prediction as pdx
from dixon_coles import DixonColesModel

HALF_LIFE_D = 90.0
HISTORY_D = 730
MIN_GAMES = 8


def load_results(conn, since: str = "2023-07-01", league: Optional[str] = None) -> list[dict]:
    """Every finished domestic league game since `since` (of one league, if
    given), with both teams' names and aliases. Cups, internationals and the
    NBA are left out."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT m.id, l.code, m.kickoff_utc, m.home_team_id, m.away_team_id,
                   th.canonical_name, ta.canonical_name, m.home_score, m.away_score
              FROM matches m
              JOIN seasons s ON s.id = m.season_id
              JOIN leagues l ON l.id = s.league_id
              JOIN teams th ON th.id = m.home_team_id
              JOIN teams ta ON ta.id = m.away_team_id
             WHERE m.kickoff_utc >= %s AND m.home_score IS NOT NULL AND m.away_score IS NOT NULL
               AND NOT l.is_cup AND NOT l.is_international AND l.code NOT LIKE 'USA-NBA%%'
               AND (%s::text IS NULL OR l.code = %s)
             ORDER BY m.kickoff_utc""", (since, league, league))
        rows = [{"id": r[0], "league": r[1], "kickoff": r[2], "home_id": r[3], "away_id": r[4],
                 "home": r[5], "away": r[6], "hs": r[7], "as": r[8]} for r in cur.fetchall()]
        cur.execute("SELECT team_id, alias FROM team_aliases")
        aliases = defaultdict(set)
        for tid, alias in cur.fetchall():
            aliases[tid].add(alias)
    for r in rows:
        r["home_names"] = {r["home"]} | aliases.get(r["home_id"], set())
        r["away_names"] = {r["away"]} | aliases.get(r["away_id"], set())
    return rows


class ResultIndex:
    """Find the result row of a Polymarket game."""

    def __init__(self, rows: list[dict]):
        self.rows = rows
        self.ts = [r["kickoff"].timestamp() for r in rows]

    def match(self, title: str, kickoff: datetime) -> Optional[tuple[dict, bool]]:
        split = fx.split_title(title)
        if split is None:
            return None
        pa, pb = split
        t = kickoff.timestamp()
        lo = bisect_left(self.ts, t - fx.MAX_KICKOFF_DELTA.total_seconds())
        hi = bisect_right(self.ts, t + fx.MAX_KICKOFF_DELTA.total_seconds())
        scored = []
        for r in self.rows[lo:hi]:
            straight = max(fx.pair_score(pa, pb, h, a) for h in r["home_names"] for a in r["away_names"])
            swapped = max(fx.pair_score(pa, pb, a, h) for h in r["home_names"] for a in r["away_names"])
            if straight > 0 or swapped > 0:
                scored.append((max(straight, swapped), straight >= swapped, r))
        if not scored:
            return None
        scored.sort(key=lambda x: -x[0])
        if len(scored) > 1 and scored[0][0] == scored[1][0]:
            return None
        s, a_is_home, row = scored[0]
        return row, a_is_home


class FormModels:
    """One Dixon-Coles fit per league per day asked, cached."""

    def __init__(self, rows: list[dict]):
        self.by_league: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            self.by_league[r["league"]].append(r)
        self.cache: dict = {}

    def model(self, league: str, day: datetime) -> Optional[tuple[DixonColesModel, dict]]:
        key = (league, day.date())
        if key in self.cache:
            return self.cache[key]
        start = day - timedelta(days=HISTORY_D)
        games = [r for r in self.by_league.get(league, []) if start <= r["kickoff"] < day]
        out = None
        if len(games) >= 100:
            data = [{"home_team": str(r["home_id"]), "away_team": str(r["away_id"]),
                     "home_goals": r["hs"], "away_goals": r["as"], "kickoff_utc": r["kickoff"],
                     "has_xg": False} for r in games]
            dc = DixonColesModel(half_life_days=HALF_LIFE_D).fit(data, ref_date=day)
            recent = defaultdict(int)
            for r in games:
                if r["kickoff"] >= day - timedelta(days=365):
                    recent[r["home_id"]] += 1
                    recent[r["away_id"]] += 1
            out = (dc, recent)
        self.cache[key] = out
        return out

    def lambdas(self, row: dict, a_is_home: bool, day: datetime) -> Optional[tuple[float, float, float]]:
        """(goals expected of the title's first team, of its second, rho)."""
        got = self.model(row["league"], day)
        if got is None:
            return None
        dc, recent = got
        h, a = dc.team_idx.get(str(row["home_id"])), dc.team_idx.get(str(row["away_id"]))
        if h is None or a is None or recent[row["home_id"]] < MIN_GAMES or recent[row["away_id"]] < MIN_GAMES:
            return None
        lh, la = dc._lambdas(h, a)
        return (lh, la, dc.rho) if a_is_home else (la, lh, dc.rho)


def day_of(kickoff: datetime) -> datetime:
    """Midnight UTC of the kick-off day: the model fitted for a day sees only
    games before it."""
    k = kickoff.astimezone(timezone.utc)
    return datetime(k.year, k.month, k.day, tzinfo=timezone.utc)


def week_of(kickoff: datetime) -> datetime:
    """Midnight UTC of the Monday of the kick-off week. The backtest refits
    once a week for speed; a game is then predicted without the results of
    its own week, which can only make the form model look worse."""
    d = day_of(kickoff)
    return d - timedelta(days=d.weekday())


def top_score(m: np.ndarray) -> tuple[int, int, float]:
    """The most likely score of a distribution and its probability."""
    x, y = np.unravel_index(int(np.argmax(m)), m.shape)
    return int(x), int(y), float(m[x, y])


def blend(lam_market: tuple[float, float, float], lam_form: tuple[float, float, float],
          w_form: float) -> tuple[float, float, float]:
    """Goals expected as a weighted geometric mean of the market's and the
    form's; rho from the market fit."""
    la = float(np.exp((1 - w_form) * np.log(lam_market[0]) + w_form * np.log(lam_form[0])))
    lb = float(np.exp((1 - w_form) * np.log(lam_market[1]) + w_form * np.log(lam_form[1])))
    return la, lb, lam_market[2]


def with_matrix(pred: dict, la: float, lb: float, rho: float) -> dict:
    """A copy of a market prediction whose score distribution is (la, lb, rho)."""
    m = pdx.dc_matrix(la, lb, rho)
    listed = {tuple(int(v) for v in c["label"].split("-")) for c in pred["cells"] if c["kind"] != "other"}
    return {**pred, "matrix": m, "la": la, "lb": lb, "rho": rho,
            "listed_mass": float(sum(m[x, y] for x, y in listed if x <= pdx.MAXG and y <= pdx.MAXG))}


# ── live: the form prediction of a game about to start ───────────────────────
#
# The agent runs once a minute, so a league's fit is kept in a file for the
# day: the results are read and the league fitted once a day, not once a run.
# The home side comes from ESPN (lab_strategy_runner.orientation), never from
# Polymarket's title order; a game ESPN cannot confirm gets no form prediction.

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "prediction_form")


def _fit_league(conn, league: str, day: datetime) -> Optional[dict]:
    """The league's strengths fitted on its results before `day`, with every
    team's names, as a plain dict that can be written to the cache."""
    since = (day - timedelta(days=HISTORY_D)).date().isoformat()
    rows = load_results(conn, since=since, league=league)
    if not rows:
        return None
    fm = FormModels(rows)
    got = fm.model(league, day)
    if got is None:
        return None
    dc, recent = got
    names: dict[str, list[str]] = {}
    for r in rows:
        if r["kickoff"] >= day - timedelta(days=365):
            names[str(r["home_id"])] = sorted(r["home_names"])
            names[str(r["away_id"])] = sorted(r["away_names"])
    return {"league": league, "day": day.date().isoformat(), "teams": dc.teams,
            "attack": [float(x) for x in dc.attack], "defense": [float(x) for x in dc.defense],
            "home_adv": float(dc.home_adv), "rho": float(dc.rho),
            "recent": {str(k): int(v) for k, v in recent.items()}, "names": names}


def league_fit(conn, league: str, day: datetime) -> Optional[dict]:
    path = os.path.join(CACHE_DIR, f"{day:%Y-%m-%d}_{league}.json")
    if os.path.exists(path):
        with open(path) as fh:
            fit = json.load(fh)
        return fit or None
    fit = _fit_league(conn, league, day)
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(path, "w") as fh:
        json.dump(fit or {}, fh)
    return fit


def team_in(fit: dict, name: str) -> Optional[str]:
    """The one team of a fitted league a Polymarket or ESPN name is, by
    fixture_match's scorer over its names and aliases. A tie is no team."""
    scored = []
    for tid, names in fit["names"].items():
        s = max(fx.team_score(name, n) for n in names)
        if s >= fx.MIN_SIDE_SCORE:
            scored.append((s, tid))
    if not scored:
        return None
    scored.sort(reverse=True)
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None
    return scored[0][1]


def lambdas_live(fit: dict, home_name: str, away_name: str) -> Optional[tuple[float, float, float]]:
    """(home goals expected, away goals expected, rho), or None when a team is
    not found, not distinct, or has too few recent games."""
    h, a = team_in(fit, home_name), team_in(fit, away_name)
    if h is None or a is None or h == a:
        return None
    if fit["recent"].get(h, 0) < MIN_GAMES or fit["recent"].get(a, 0) < MIN_GAMES:
        return None
    idx = {t: i for i, t in enumerate(fit["teams"])}
    if h not in idx or a not in idx:
        return None
    hi, ai = idx[h], idx[a]
    lh = float(np.exp(fit["attack"][hi] + fit["defense"][ai] + fit["home_adv"]))
    la = float(np.exp(fit["attack"][ai] + fit["defense"][hi]))
    return lh, la, float(fit["rho"])
