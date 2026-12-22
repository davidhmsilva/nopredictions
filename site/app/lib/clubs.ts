/** The clubs a rule can name, as ESPN calls them this season, and how our past
 *  results spell each one (clubs.json, written by ingest/build_club_list.py).
 *
 *  agent/clubs.py reads the same file, so a club accepted here is one the agents
 *  can find on a fixture. Server only: nobody's browser needs 584 names.
 */

import data from './clubs.json'

const CLUBS = data.leagues as Record<string, Record<string, string | null>>

/** Case and accents aside: "atletico madrid" is Atlético Madrid. */
const plain = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim()

/** The one club this name means, and its league. Null when it is on no list, or in
 *  two leagues (Santos) with nothing to say which. */
export function findClub(name: string, leagues?: readonly string[] | null): { league: string; club: string } | null {
  const key = plain(name)
  const hits = Object.entries(CLUBS)
    .filter(([code]) => !leagues?.length || leagues.includes(code))
    .flatMap(([league, clubs]) =>
      Object.keys(clubs).filter((club) => plain(club) === key).map((club) => ({ league, club })),
    )
  return hits.length === 1 ? hits[0] : null
}

/** Is this exact club in one of these leagues this season? Same question as
 *  run_blocker in agent/lab_strategy_runner.py. */
export function inLeagues(club: string, leagues: readonly string[] | null): boolean {
  return (leagues?.length ? leagues : Object.keys(CLUBS)).some((code) => club in (CLUBS[code] ?? {}))
}

/** The spelling our past results use, or null when we hold no past games of this
 *  club in its league (just promoted or relegated, or new to us). */
export function pastName(club: string, leagues: readonly string[] | null): string | null {
  for (const code of leagues?.length ? leagues : Object.keys(CLUBS)) {
    const past = CLUBS[code]?.[club]
    if (past) return past
  }
  return null
}

/** The clubs of a league, for the model to choose from. */
export function clubsOf(league: string): string[] {
  return Object.keys(CLUBS[league] ?? {})
}
