/** A pre-match agent's strategy, in words: what it backs, which games it
 *  takes, and where it looks.
 *
 *  This is the step the app exists for — the user's idea turned into a rule
 *  they can read — so it is built from the SPEC, field by field, never from
 *  the model's paraphrase: what the page says will run is exactly what the
 *  runner reads. The live rule has its own (describeInplay, lib/inplaySpec).
 *
 *  Client-safe. Odds go through the caller's formatter, so every reader sees
 *  their own format.
 */

import { LEAGUES, NO_OU_LEAGUES, RUN_CAP, isRelative, leagueName, seasonName, type Spec } from './backtest'
import { describeInplay, inplayBuyText, isInplaySpec, type InplaySpec } from './inplaySpec'
import type { NoPast, PastHalfTimes } from './labRun'

export interface StrategyText {
  /** What it backs, as one line. */
  bet: string
  /** Every condition a game has to meet. Empty means every game qualifies. */
  when: string[]
  /** Where it looks. */
  where: string
}

const LEAGUE_NAME = new Map<string, string>(LEAGUES.map((l) => [l.code, `${l.name} (${l.country})`]))

/** Who "the team" is, in a rule about one. */
function subject(s: Spec): string {
  return s.team ?? (s.fav_status === 'underdog' ? 'the underdog' : s.fav_status === 'favorite' ? 'the favourite' : 'the team')
}

function bet(s: Spec): string {
  const does = s.market === 'ht' ? 'be leading at half-time' : 'win'
  if (s.side === 'team') {
    const who = subject(s)
    return `${who.charAt(0).toUpperCase()}${who.slice(1)} to ${does}, home or away`
  }
  if (s.side === 'opponent') return `Whoever plays ${subject(s)} to ${does}`
  if (s.side === 'home' && s.home_team) return `${s.home_team} to ${does}, at home`
  if (s.side === 'away' && s.away_team) return `${s.away_team} to ${does}, away from home`
  if (s.market === 'ou25') return `${s.side === 'over' ? 'Over' : 'Under'} 2.5 goals in the match`
  if (s.side === 'draw') return s.market === 'ht' ? 'Level at half-time' : 'The draw'
  return `The ${s.side} team to ${does}`
}

/** "between a and b", "a or more", "b or fewer" — null when neither bound. */
function range(
  lo: number | null | undefined,
  hi: number | null | undefined,
  show: (v: number) => string = (v) => String(v),
  words: { more: string; less: string } = { more: 'or more', less: 'or fewer' },
): string | null {
  if (lo != null && hi != null) return lo === hi ? show(lo) : `between ${show(lo)} and ${show(hi)}`
  if (lo != null) return `${show(lo)} ${words.more}`
  if (hi != null) return `${show(hi)} ${words.less}`
  return null
}

const oneDp = (v: number) => v.toFixed(1)

/** Who "the team" is in a condition about the backed side. */
function backed(s: Spec): string {
  return s.side === 'home' ? 'the home team' : s.side === 'away' ? 'the away team' : 'the team'
}

type TeamPrefix = 'home' | 'away' | 'team' | 'opp'

/** One bound pair of one team's figure. Named keys are checked by Spec; these
 *  are built, so the loop below can read every prefix the same way. */
function bounds(s: Spec, prefix: TeamPrefix, figure: string): [number | null | undefined, number | null | undefined] {
  const o = s as unknown as Record<string, number | null | undefined>
  return [o[`${prefix}_${figure}_min`], o[`${prefix}_${figure}_max`]]
}

/** Its last game, in the words a bettor uses for it. */
function lastGame(who: string, lo: number | null | undefined, hi: number | null | undefined): string | null {
  if (lo == null && hi == null) return null
  if (lo === 0 && hi === 0) return `${who} drew its last game`
  if (lo === 0 && hi == null) return `${who} did not lose its last game`
  if (lo == null && hi === 0) return `${who} did not win its last game`
  if (lo === 1 && hi == null) return `${who} won its last game`
  if (lo != null && lo > 1 && hi == null) return `${who} won its last game by ${lo} or more goals`
  if (lo == null && hi === -1) return `${who} lost its last game`
  if (lo == null && hi != null && hi < -1) return `${who} lost its last game by ${-hi} or more goals`
  return `${who}'s goal difference in its last game was ${range(lo, hi, (v) => (v > 0 ? `+${v}` : String(v)), { more: 'or better', less: 'or worse' })}`
}

/** A run, in the same words. `words` is how to say it: 3 → "won 3 or more in a row". */
function run(
  who: string,
  lo: number | null | undefined,
  hi: number | null | undefined,
  words: { many: (n: string) => string; last: string; notLast: string },
): string | null {
  if (lo == null && hi == null) return null
  if (lo === 1 && hi == null) return `${who} ${words.last}`
  if (lo == null && hi === 0) return `${who} ${words.notLast}`
  const r = range(lo, hi, (v) => (v >= RUN_CAP ? `${RUN_CAP}` : String(v)))
  return `${who} ${words.many(r as string)}`
}

const RUNS = {
  win_run: { many: (n: string) => `has won ${n} in a row`, last: 'won its last game', notLast: 'did not win its last game' },
  unbeaten_run: { many: (n: string) => `is unbeaten in ${n}`, last: 'did not lose its last game', notLast: 'lost its last game' },
  loss_run: { many: (n: string) => `has lost ${n} in a row`, last: 'lost its last game', notLast: 'did not lose its last game' },
  winless_run: { many: (n: string) => `has gone ${n} without a win`, last: 'did not win its last game', notLast: 'won its last game' },
} as const

/** Which end of the ground "its last 5" means, for each way of naming a team. */
const VENUE_WORDS: Record<TeamPrefix, string> = {
  home: 'home games',
  away: 'away games',
  team: 'games at this end (home or away, as it is today)',
  opp: 'games at this end (home or away, as it is today)',
}

/** Everything a football rule asks about one team's recent games. */
function teamLines(s: Spec, prefix: TeamPrefix, who: string): string[] {
  const out: (string | null)[] = []
  const said = (figure: string, line: (r: string) => string, show?: (v: number) => string) => {
    const [lo, hi] = bounds(s, prefix, figure)
    const r = range(lo, hi, show)
    if (r) out.push(line(r))
  }
  said('rest_days', (r) => `${who} had ${r} days of rest`)
  out.push(lastGame(who, ...bounds(s, prefix, 'last_gd')))
  for (const [figure, words] of Object.entries(RUNS)) out.push(run(who, ...bounds(s, prefix, figure), words))
  said('form_pts5', (r) => `${who} took ${r} points from its last 5 league games`)
  said('venue_pts5', (r) => `${who} took ${r} points from its last 5 ${VENUE_WORDS[prefix]}`)
  said('avg_tg5', (r) => `${who}'s last 5 games averaged ${r} goals`, oneDp)
  said('avg_gf5', (r) => `${who} scored ${r} goals a game over its last 5`, oneDp)
  said('avg_ga5', (r) => `${who} conceded ${r} goals a game over its last 5`, oneDp)
  // The same condition twice is one line: a win_run of 1 and a last_gd of +1 say the same.
  return Array.from(new Set(out.filter((l): l is string => l != null)))
}

const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1)

export function describeSpec(s: Spec, odds: (decimal: number) => string): StrategyText {
  const when: string[] = []
  const relative = isRelative(s)
  const team = cap(subject(s))

  if (relative) {
    // "The draw" and "over 2.5" do not name a team; the rule still does.
    if (s.team && s.side !== 'team' && s.side !== 'opponent') when.push(`${s.team} is playing, home or away`)
    if (s.team && s.fav_status) when.push(`${s.team} is the ${s.fav_status === 'favorite' ? 'favourite' : 'underdog'}`)
  } else if (s.fav_status && (s.side === 'home' || s.side === 'away')) {
    when.push(`${backed(s).replace(/^t/, 'T')} is the ${s.fav_status === 'favorite' ? 'favourite' : 'underdog'}`)
  }
  // The club it backs is already in the bet.
  if (s.home_team && s.side !== 'home') when.push(`Home team: ${s.home_team}`)
  if (s.away_team && s.side !== 'away') when.push(`Away team: ${s.away_team}`)
  // Team lists: Create never writes them, but the runner obeys them and some of
  // the operator's agents have them, so an agent copied from the Marketplace must
  // not read as broader than it is.
  const lists = s as unknown as Record<string, string[] | undefined>
  for (const [side, key] of [['Home', 'home'], ['Away', 'away']] as const) {
    const only = lists[`${key}_team_in`]
    const not = lists[`${key}_team_not_in`]
    if (only?.length) when.push(`${side} team is one of: ${only.join(', ')}`)
    if (not?.length) when.push(`${side} team is not: ${not.join(', ')}`)
  }

  const o = range(s.odds_min, s.odds_max, odds, { more: 'or longer', less: 'or shorter' })
  if (o) when.push(`The${s.market === 'ht' ? ' half-time' : ''} odds are ${o}`)

  when.push(...teamLines(s, 'home', s.home_team ?? 'The home team'))
  when.push(...teamLines(s, 'away', s.away_team ?? 'The away team'))
  when.push(...teamLines(s, 'team', team))
  when.push(...teamLines(s, 'opp', 'Its opponent'))

  if (s.season_start != null || s.season_end != null) {
    const season = (y: number) => seasonName(y, s.leagues)
    const r =
      s.season_start != null && s.season_end != null
        ? `${season(s.season_start)} to ${season(s.season_end)}`
        : s.season_start != null
          ? `${season(s.season_start)} onwards`
          : `up to ${season(s.season_end as number)}`
    when.push(`Seasons ${r}`)
  }

  const where = s.leagues?.length
    ? s.leagues.map((c) => LEAGUE_NAME.get(c) ?? c).join(', ')
    : s.market === 'ou25'
      ? `Every league with Over/Under prices — ${LEAGUES.length - NO_OU_LEAGUES.size} competitions`
      : `Every league we cover — ${LEAGUES.length} competitions`

  return { bet: bet(s), when, where }
}

/** The strategy in one line, for a card: what it backs and where — or, for a
 *  live rule, what it buys during the match. */
export function strategyLine(spec: Spec | InplaySpec | null, odds: (decimal: number) => string): string {
  if (!spec) return 'A hand-written agent'
  if (isInplaySpec(spec)) {
    const b = inplayBuyText(spec)
    return `${b.charAt(0).toUpperCase()}${b.slice(1)}, during the match`
  }
  const t = describeSpec(spec, odds)
  const where = spec.leagues?.length
    ? spec.leagues.length > 2
      ? `${spec.leagues.length} leagues`
      : spec.leagues.map(leagueName).join(' · ')
    : 'every league'
  const more = t.when.length ? ` · ${t.when.length} condition${t.when.length === 1 ? '' : 's'}` : ''
  return `${t.bet} · ${where}${more}`
}

/** The whole rule as sentences, for someone to change on Create ("Build a variation").
 *  One idea makes several agents, so the idea does not say which of them this one is.
 *  Decimal odds: the text goes back to the model, not to a reader's preference. */
export function strategyWords(spec: Spec | InplaySpec): string {
  if (isInplaySpec(spec)) return describeInplay(spec).summary
  const t = describeSpec(spec, (d) => d.toFixed(2))
  return [t.bet, ...t.when, t.where].join('. ')
}

/** "2012–2026", from the first and last game of a past. */
export function yearsText(from: string | null, to: string | null): string {
  const [a, b] = [from, to].map((d) => (d ? new Date(d).getUTCFullYear() : null))
  return a === b ? String(a ?? '') : `${a}–${b}`
}

/** What past games say about a rule they cannot backtest. They hold the half-time score
 *  and no half-time price, so how often it came in is known and what it made is not. */
export function pastLine(p: PastHalfTimes | NoPast, odds: (decimal: number) => string): string {
  if (p.kind === 'none') {
    return p.why === 'live'
      ? 'A bet made during the match cannot be replayed on past games. The record it builds is the test.'
      : 'This club is new to its league here, so there are no past games to test this on.'
  }
  if (!p.n) return 'No past game fitted this rule.'
  const [hits, n] = [p.hits, p.n].map((x) => x.toLocaleString('en-US'))
  const often = `It came in ${hits} times in ${n} past games, ${yearsText(p.from, p.to)} (${Math.round((p.hits / p.n) * 100)}%)`
  const needs = p.hits ? `, so it pays at odds better than ${odds(p.n / p.hits)}` : ''
  return `${often}${needs}. We hold no half-time odds, so what it would have made is not known.`
}
