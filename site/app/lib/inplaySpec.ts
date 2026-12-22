/** Live rules: the language of an agent that trades during the match, shared
 *  by the site and the runner.
 *
 *  A pre-match spec (lib/backtest.ts) is a filter over finished games. An
 *  in-play spec is a TRIGGER on a live match plus an EXIT: enter the first
 *  poll where every condition holds, then either hold to the end, sell N
 *  minutes after a goal, or sell at a minute. agent/lab_inplay_runner.py
 *  evaluates exactly these fields, on the same api-football poll as the
 *  operator's pressure arms — ⚠️ change a field here and change it there.
 *
 *  Client-safe: no server imports.
 */
import { leagueName } from './backtest'

export type InplayMarket = 'win' | 'draw' | 'next_goal'
export type InplayTeam = 'favourite' | 'underdog' | 'home' | 'away' | 'named'
export type InplayScore = 'any' | 'level' | 'goalless' | 'team_ahead' | 'team_behind'
export type InplayPressure = 'none' | 'team' | 'either' | 'match'
export type InplayExit = 'hold' | 'after_goal' | 'at_minute'

export interface InplaySpec {
  kind: 'inplay'
  market: InplayMarket
  /** Whose win is bought, and whose score / pressure / kick-off price the
   *  conditions read. Required for 'win' and for every team-relative field. */
  team: InplayTeam | null
  /** The club, when team is 'named', by its name in lib/clubs. The rule then only
   *  looks at that club's matches. */
  team_name?: string | null
  /** That team's odds at kick-off: Polymarket's raw "Will <team> win?" price,
   *  the last read before the ball is kicked. */
  ko_odds_min: number | null
  ko_odds_max: number | null
  minute_min: number
  minute_max: number
  score: InplayScore
  pressure: InplayPressure
  pressure_level: 'pressing' | 'dominating'
  pressure_window: 'match' | 'last15'
  /** The price paid, in decimal odds. */
  odds_min: number | null
  odds_max: number | null
  exit: InplayExit
  exit_goal: 'any' | 'team' | 'opponent'
  exit_wait_min: number
  exit_minute: number | null
  leagues: string[] | null
}

/** The danger-index gates behind the two words. Per side: own index, and how
 *  far above the opponent's. 'match' reads the average of the two ends.
 *  pressing   = s18's gate, about the top quartile of readings;
 *  dominating = about the top decile (per-side p90 29, gap p90 28). */
export const PRESSURE_GATES = {
  pressing: { own: 19, gap: 20, match: 19 },
  dominating: { own: 29, gap: 28, match: 25 },
} as const

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))
const odds = (v: unknown) => (typeof v === 'number' && v > 1 ? Math.round(v * 100) / 100 : null)

/** Who a name is, among the clubs an agent can follow (findClub in lib/clubs, passed
 *  in because that list stays on the server). */
type FindClub = (name: string, leagues?: readonly string[] | null) => { league: string; club: string } | null

const VALUES = {
  market: ['win', 'draw', 'next_goal'],
  team: ['favourite', 'underdog', 'home', 'away', 'named'],
  score: ['any', 'level', 'goalless', 'team_ahead', 'team_behind'],
  pressure: ['none', 'team', 'either', 'match'],
  pressure_level: ['pressing', 'dominating'],
  pressure_window: ['match', 'last15'],
  exit: ['hold', 'after_goal', 'at_minute'],
  exit_goal: ['any', 'team', 'opponent'],
} as const

const ODDS = ['ko_odds_min', 'ko_odds_max', 'odds_min', 'odds_max']
const MINUTES = ['minute_min', 'minute_max', 'exit_wait_min', 'exit_minute']
const FIELDS = new Set<string>(['kind', 'team_name', 'leagues', ...Object.keys(VALUES), ...ODDS, ...MINUTES])

/** Anything → a valid InplaySpec, or null with the reason it cannot run.
 *  Used on the model's output AND on what a browser posts to /api/agents:
 *  the runner never sees a field this did not check. What is not said takes its
 *  default; what is said and not understood is refused, because leaving it out
 *  would run a wider rule than the one described. */
export function cleanInplay(
  input: unknown,
  leagueCodes: Set<string>,
  findClub: FindClub,
): { spec: InplaySpec | null; error: string | null } {
  const no = (error: string) => ({ spec: null, error })
  if (!input || typeof input !== 'object') return no('Not an in-play rule.')
  const s = input as Record<string, unknown>
  const said = (k: string) => s[k] != null && s[k] !== ''
  for (const k of Object.keys(s)) if (said(k) && !FIELDS.has(k)) return no(`A live rule cannot read "${k}".`)
  for (const [k, known] of Object.entries(VALUES)) {
    if (said(k) && !(known as readonly unknown[]).includes(s[k])) return no(`A live rule cannot read ${k} "${s[k]}".`)
  }
  for (const k of [...ODDS, ...MINUTES]) {
    const v = s[k]
    if (said(k) && (typeof v !== 'number' || !Number.isFinite(v))) return no(`"${k}" has to be a number.`)
    // 0 is no limit. 0.55 is a probability, and dropping it would drop the limit.
    if (ODDS.includes(k) && typeof v === 'number' && v !== 0 && v <= 1) return no(`"${k}" has to be decimal odds.`)
  }
  // A club said and not followed would leave a rule about every match.
  if (said('team_name') && s.team !== 'named') return no('A rule with a club in it has to be about that club.')
  const pick = <K extends keyof typeof VALUES>(k: K, dflt: (typeof VALUES)[K][number]) =>
    said(k) ? (s[k] as (typeof VALUES)[K][number]) : dflt

  const spec: InplaySpec = {
    kind: 'inplay',
    market: pick('market', 'win'),
    team: said('team') ? (s.team as InplayTeam) : null,
    ko_odds_min: odds(s.ko_odds_min),
    ko_odds_max: odds(s.ko_odds_max),
    minute_min: clamp(Math.round(Number(s.minute_min) || 5), 1, 90),
    minute_max: clamp(Math.round(Number(s.minute_max) || 85), 1, 90),
    score: pick('score', 'any'),
    pressure: pick('pressure', 'none'),
    pressure_level: pick('pressure_level', 'pressing'),
    pressure_window: pick('pressure_window', 'match'),
    odds_min: odds(s.odds_min),
    odds_max: odds(s.odds_max),
    exit: pick('exit', 'hold'),
    exit_goal: pick('exit_goal', 'any'),
    exit_wait_min: clamp(Math.round(Number(s.exit_wait_min) || 5), 1, 15),
    exit_minute: null,
    leagues: null,
  }
  if (spec.exit === 'at_minute') {
    const m = Math.round(Number(s.exit_minute))
    if (!Number.isFinite(m) || m < 2 || m > 90) return no('Sell at which minute? It needs one between 2 and 90.')
    spec.exit_minute = m
  }
  if (Array.isArray(s.leagues) && s.leagues.length) {
    const ls = s.leagues.filter((c): c is string => typeof c === 'string' && leagueCodes.has(c))
    if (!ls.length) return no('No agent can bet in that league.')
    spec.leagues = ls
  }
  if (spec.team === 'named') {
    const name = typeof s.team_name === 'string' ? s.team_name : ''
    const found = findClub(name, spec.leagues) ?? findClub(name)
    if (!found) return no(`${name || 'The team in this rule'} is not a club an agent can follow this season.`)
    spec.team_name = found.club
    spec.leagues = [found.league]
  }
  if (spec.minute_min > spec.minute_max) return no('The entry window ends before it starts.')
  if (spec.ko_odds_min && spec.ko_odds_max && spec.ko_odds_min > spec.ko_odds_max)
    return no('The kick-off odds band is upside down.')
  if (spec.odds_min && spec.odds_max && spec.odds_min > spec.odds_max) return no('The price band is upside down.')

  const needsTeam =
    spec.market === 'win' ||
    spec.score === 'team_ahead' ||
    spec.score === 'team_behind' ||
    spec.pressure === 'team' ||
    (spec.exit === 'after_goal' && spec.exit_goal !== 'any') ||
    spec.ko_odds_min != null ||
    spec.ko_odds_max != null
  if (needsTeam && !spec.team)
    return no('This rule needs to say which team: a club, the favourite, the underdog, home or away.')
  if (spec.exit === 'at_minute' && spec.exit_minute! <= spec.minute_min)
    return no('The sell minute comes before the agent could have bought.')
  return { spec, error: null }
}

export function isInplaySpec(x: unknown): x is InplaySpec {
  return Boolean(x && typeof x === 'object' && (x as { kind?: unknown }).kind === 'inplay')
}

const TEAM_TEXT: Record<Exclude<InplayTeam, 'named'>, string> = {
  favourite: 'the favourite',
  underdog: 'the underdog',
  home: 'the home side',
  away: 'the away side',
}

/** Who the rule is about, or null when it is about the match. */
function who(s: InplaySpec): string | null {
  return s.team === 'named' ? (s.team_name ?? 'the team') : s.team && TEAM_TEXT[s.team]
}

function band(lo: number | null, hi: number | null): string {
  if (lo && hi) return `${lo.toFixed(2)}–${hi.toFixed(2)}`
  if (lo) return `${lo.toFixed(2)} or longer`
  if (hi) return `${hi.toFixed(2)} or shorter`
  return ''
}

/** What a live rule buys, lower-case, as the middle of a sentence. */
export function inplayBuyText(s: InplaySpec): string {
  return s.market === 'win' ? `${who(s)} to win` : s.market === 'draw' ? 'the draw' : 'one more goal in the match'
}

/** The rule in plain English, built from the spec itself — so what the page
 *  says will run is exactly what will run, not the model's paraphrase. */
export function describeInplay(s: InplaySpec): { entry: string[]; exit: string; summary: string } {
  const team = who(s)
  const buy = inplayBuyText(s)
  const entry: string[] = []
  if (s.team === 'named' && s.market !== 'win') entry.push(`${team} is playing`)
  if (s.team && (s.ko_odds_min || s.ko_odds_max))
    entry.push(`${team} was ${band(s.ko_odds_min, s.ko_odds_max)} to win at kick-off`)
  else if (s.team === 'favourite' || s.team === 'underdog') entry.push(`${team} as priced at kick-off`)
  entry.push(`between minute ${s.minute_min} and ${s.minute_max}`)
  const scoreText: Record<InplayScore, string | null> = {
    any: null,
    level: 'the score is level',
    goalless: 'it is still 0-0',
    team_ahead: `${team} is ahead`,
    team_behind: `${team} is behind`,
  }
  if (scoreText[s.score]) entry.push(scoreText[s.score]!)
  if (s.pressure !== 'none') {
    const g = PRESSURE_GATES[s.pressure_level]
    const span = s.pressure_window === 'match' ? 'over the whole match so far' : 'over the last 15 minutes'
    if (s.pressure === 'match') entry.push(`the game is open — combined pressure ${g.match}+ ${span}`)
    else
      entry.push(
        `${s.pressure === 'team' ? team : 'either side'} is ${s.pressure_level} — pressure ${g.own}+ and ${g.gap}+ above the other side, ${span}`,
      )
  }
  if (s.odds_min || s.odds_max) entry.push(`the price is ${band(s.odds_min, s.odds_max)}`)
  if (s.leagues) entry.push(`in ${s.leagues.map(leagueName).join(', ')}`)

  const goal = s.exit_goal === 'any' ? 'any goal' : s.exit_goal === 'team' ? `a goal by ${team}` : `a goal against ${team}`
  const exit =
    s.exit === 'hold'
      ? 'Held to the final whistle and settled by the result.'
      : s.exit === 'at_minute'
        ? `Sold at the bid at minute ${s.exit_minute}; if the market settles first, it settles.`
        : `Sold at the bid ${s.exit_wait_min} minute${s.exit_wait_min === 1 ? '' : 's'} after ${goal} (a goal that does not stand cancels the clock). With no such goal, held to the end.`
  return { entry, exit, summary: `Buy ${buy} when ${entry.join(', ')}. ${exit}` }
}
