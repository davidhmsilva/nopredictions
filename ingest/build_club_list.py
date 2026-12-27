"""build_club_list.py — the clubs a rule on Create may name, by league.

    cd ingest && source .venv/bin/activate && python build_club_list.py

Writes site/app/lib/clubs.json: for every league ESPN covers, its current clubs
under ESPN's own names (one request a league), each with the spelling our results
use ("Atlético Madrid" is "Ath Madrid" there), linked by the games both hold. The
site offers these names to the model and tests them under the second one; the
runners recognise a club in a fixture by the first (agent/clubs.py). Two copies of
the list is how a rule on Paris Saint-Germain would come to back Paris FC, so
there is one.

A club gets null instead of a history spelling when it has none (promoted from a
league we do not hold), or when its spelling sits inside another club's in the
same league: run_backtest matches `ILIKE '%name%'`, so "Dundee" would also count
Dundee United's games.

⚠️ Run it again when a season starts, with CURRENT_SEASON (lab_strategy_runner.py,
lib/agents.ts): a promoted club is not in the list until then.

Read-only on the database.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import psycopg2
import requests
from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "agent"))
load_dotenv(os.path.join(HERE, ".env"))

import espn_stats                                              # noqa: E402
from lab_strategy_runner import CURRENT_SEASON, ESPN_CODE      # noqa: E402

OUT = os.path.join(HERE, "..", "site", "app", "lib", "clubs.json")


def clubs_now(code: str) -> list[tuple[str, str]]:
    """(ESPN id, ESPN name) of every club in a league this season. Raises when ESPN
    does not answer: a list missing one league would drop its clubs from Create."""
    # No User-Agent of our own: espn_stats says why.
    res = requests.get(f"{espn_stats.BASE}/{ESPN_CODE[code]}/teams", timeout=15)
    res.raise_for_status()
    teams = res.json()["sports"][0]["leagues"][0]["teams"]
    return [(str(t["team"]["id"]), t["team"]["displayName"]) for t in teams]


def spelled_apart(name: str, others: set[str]) -> bool:
    """Would `ILIKE '%name%'` count this club and nobody else?"""
    return not any(name.lower() in o.lower() for o in others if o != name)


def build(now: dict[str, list], linked: list, history: list) -> dict:
    """now      {lab league code: [(espn id, espn name)]}
    linked   (espn id, history name, last season) over games in both sources
    history  (lab league code, history name), every season. Pure."""
    spelling: dict[str, tuple[int, str]] = {}
    for espn_id, name, last in linked:
        # A club our results spell two ways is asked for under the latest.
        if espn_id not in spelling or last > spelling[espn_id][0]:
            spelling[espn_id] = (last, name)
    names_in = defaultdict(set)
    for code, name in history:
        names_in[code].add(name)
    out: dict[str, dict[str, str | None]] = {}
    for code, clubs in now.items():
        out[code] = {}
        for espn_id, name in sorted(clubs, key=lambda c: c[1]):
            hist = spelling.get(espn_id, (0, None))[1]
            ok = hist in names_in[code] and spelled_apart(hist, names_in[code])
            out[code][name] = hist if ok else None
    return out


def main() -> None:
    with ThreadPoolExecutor(6) as pool:
        now = dict(zip(ESPN_CODE, pool.map(clubs_now, ESPN_CODE)))
    # The transaction pooler: the session one is held by the daemons.
    conn = psycopg2.connect(os.environ["DATABASE_URL"].replace(":5432/", ":6543/"), connect_timeout=10)
    with conn, conn.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute("SET LOCAL statement_timeout = '30s'")
        cur.execute("""SELECT e.home_espn_id::text, b.home_team, max(b.season_start)
                         FROM bt_features b JOIN espn_matches e ON e.match_id = b.match_id GROUP BY 1, 2""")
        linked = cur.fetchall()
        cur.execute("SELECT DISTINCT league_code, home_team FROM bt_features")
        history = cur.fetchall()
    leagues = build(now, linked, history)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"season": CURRENT_SEASON, "leagues": leagues}, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    n = Counter(v is not None for clubs in leagues.values() for v in clubs.values())
    print(f"{sum(n.values())} clubs in {len(leagues)} leagues, {n[True]} with a history")
    for code, clubs in leagues.items():
        without = [c for c, h in clubs.items() if h is None]
        print(f"  {code:8s} {len(clubs)}" + (f"  no history: {', '.join(without)}" if without else ""))


if __name__ == "__main__":
    main()
