/** What past games say about a strategy. Server only.
 *
 *  One path for every strategy, so an idea typed on Create, one of ours, and the
 *  numbers stored with a saved agent can never disagree.
 */

import { unstable_cache } from 'next/cache'
import { getSql } from './db'
import {
  computeStats,
  flatLegs,
  mergeBacktests,
  verdict,
  type BacktestStats,
  type RawBacktest,
  type Spec,
} from './backtest'
import { pastName } from './clubs'
import { isInplaySpec, type InplaySpec } from './inplaySpec'

/** One bet the test would have made: `run_backtest_recent()` (db/074). */
export interface RecentBet {
  kickoff: string
  league: string
  home: string
  away: string
  home_score: number | null
  away_score: number | null
  odds: number
  won: boolean
  pnl: number
}

/** A backtest: every past game that fits, bought at the closing price. */
export interface PastBets {
  kind: 'bets'
  stats: BacktestStats
  verdict: ReturnType<typeof verdict>
  seasons: RawBacktest['seasons']
  monthly: RawBacktest['monthly']
  recent: RecentBet[]
  notes: string[]
}

/** How often a half-time bet came in. Our past games hold the half-time score and no
 *  half-time price, so what it would have made cannot be said. */
export interface PastHalfTimes {
  kind: 'half_time'
  n: number
  hits: number
  from: string | null
  to: string | null
}

/** Nothing to say: a live rule cannot be replayed, and a club new to its league has
 *  no past games in it here. */
export interface NoPast {
  kind: 'none'
  why: 'live' | 'new_club'
}

export type Past = PastBets | PastHalfTimes | NoPast

/** A rule as the plain ones it stands for, clubs spelled as our past results spell
 *  them. Null when one of its clubs has no past here. */
function pastLegs(spec: Spec): Spec[] | null {
  const out: Spec[] = []
  for (const leg of flatLegs(spec)) {
    const home = leg.home_team && pastName(leg.home_team, leg.leagues)
    const away = leg.away_team && pastName(leg.away_team, leg.leagues)
    if ((leg.home_team && !home) || (leg.away_team && !away)) return null
    out.push({ ...leg, home_team: home || null, away_team: away || null })
  }
  return out
}

/** One leg at a time: Postgres only reads plain rules. */
async function backtest(legs: Spec[]): Promise<PastBets> {
  const sql = getSql()
  const raws: RawBacktest[] = []
  for (const leg of legs) {
    const [row] = await sql`SELECT run_backtest(${sql.json(leg as never)}) AS r`
    raws.push(row.r as RawBacktest)
  }
  const raw = mergeBacktests(raws)

  // The list of games is a picture of the totals, not part of them: a database
  // without db/074 still returns a result, just without the list.
  let recent: RecentBet[] = []
  if (raw.n > 0) {
    try {
      for (const leg of legs) {
        const [row] = await sql`SELECT run_backtest_recent(${sql.json(leg as never)}, 8) AS r`
        recent.push(...((row.r as RecentBet[]) ?? []))
      }
      recent = recent.sort((a, b) => b.kickoff.localeCompare(a.kickoff)).slice(0, 8)
    } catch (err) {
      console.error('recent bets', err)
    }
  }

  const stats = computeStats(raw)
  return {
    kind: 'bets',
    stats,
    verdict: verdict(stats),
    seasons: raw.seasons,
    monthly: raw.monthly,
    recent,
    notes: [
      'Every bet is 1 unit at Pinnacle’s closing price, the hardest price there is to beat.',
      'Rest days and form only count league games: cups are not in our results.',
    ],
  }
}

/** The filters of run_backtest over the same games, counting half-times. The odds
 *  limits are left out: they are about a half-time price, and there is none here. */
async function halfTimes(legs: Spec[]): Promise<PastHalfTimes> {
  const sql = getSql()
  const out: PastHalfTimes = { kind: 'half_time', n: 0, hits: 0, from: null, to: null }
  for (const leg of legs) {
    const s = leg as unknown as Record<string, number | null | undefined>
    // The three figures run_backtest reads itself; bt_recent_games_fit has the others.
    const figures = ['home', 'away'].flatMap((end) =>
      ['rest_days', 'form_pts5', 'avg_tg5'].flatMap((f) => {
        const [col, lo, hi] = [`${end}_${f}`, s[`${end}_${f}_min`], s[`${end}_${f}_max`]]
        return [
          lo != null ? sql`and f.${sql(col)} >= ${lo}` : sql``,
          hi != null ? sql`and f.${sql(col)} <= ${hi}` : sql``,
        ]
      }),
    )
    const [own, other] = leg.side === 'home' ? ['H', 'A'] : ['A', 'H']
    const fav = leg.fav_status === 'favorite' ? own : leg.fav_status === 'underdog' ? other : null
    const [r] = await sql<{ n: number; hits: number; from: Date | null; to: Date | null }[]>`
      select count(*)::int as n,
             count(*) filter (where sign(f.ht_home - f.ht_away) =
                                    ${leg.side === 'home' ? 1 : leg.side === 'away' ? -1 : 0})::int as hits,
             min(f.kickoff_utc) as "from", max(f.kickoff_utc) as "to"
        from public.bt_features f
       where f.ht_home is not null and f.ht_away is not null
         ${leg.leagues ? sql`and f.league_code in ${sql(leg.leagues)}` : sql``}
         ${leg.season_start != null ? sql`and f.season_start >= ${leg.season_start}` : sql``}
         ${leg.home_team ? sql`and f.home_team = ${leg.home_team}` : sql``}
         ${leg.away_team ? sql`and f.away_team = ${leg.away_team}` : sql``}
         ${fav ? sql`and f.fav_side = ${fav}` : sql``}
         ${figures}
         and public.bt_recent_games_fit(f, ${sql.json(leg as never)})
    `
    out.n += r.n
    out.hits += r.hits
    const [from, to] = [r.from?.toISOString() ?? null, r.to?.toISOString() ?? null]
    if (from && (!out.from || from < out.from)) out.from = from
    if (to && (!out.to || to > out.to)) out.to = to
  }
  return out
}

export async function pastOf(spec: Spec | InplaySpec): Promise<Past> {
  if (isInplaySpec(spec)) return { kind: 'none', why: 'live' }
  const legs = pastLegs(spec)
  if (!legs) return { kind: 'none', why: 'new_club' }
  return spec.market === 'ht' ? halfTimes(legs) : backtest(legs)
}

const cached = unstable_cache((key: string) => pastOf(JSON.parse(key)), ['past-v1'], { revalidate: 24 * 3600 })

/** The same, remembered for a day: the results change when a season is added, not by
 *  the minute, and the same strategy is tested when it is shown and when it is saved. */
export function pastOfCached(spec: Spec | InplaySpec): Promise<Past> {
  return cached(specKey(spec))
}

/** Stable key: the same spec with its keys in another order is the same strategy. */
export function specKey(spec: Spec | InplaySpec): string {
  const known = Object.entries(spec).filter(([, v]) => v != null)
  return JSON.stringify(Object.fromEntries(known.sort(([a], [b]) => a.localeCompare(b))))
}
