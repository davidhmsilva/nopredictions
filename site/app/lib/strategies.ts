/** One idea → several strategies an agent can run. Server only.
 *
 *  Three doors lead to an agent, and every one goes through cleanStrategy: the model's
 *  reply, our own list, and what a browser posts back when it presses Run.
 */

import {
  BOUNDS,
  LEAGUES,
  LEAGUE_CODES,
  NO_OU_LEAGUES,
  RUN_CAP,
  SIDES,
  isRelative,
  namesItsTeam,
  type Spec,
} from './backtest'
import { askJson } from './claudeJson'
import { findClub } from './clubs'
import { within } from './deadline'
import { cleanInplay, isInplaySpec, type InplaySpec } from './inplaySpec'
import { pastOfCached, specKey, type Past } from './labRun'
import { MAX_STRATEGIES, STRATEGY_PROMPT } from './strategyPrompt'

export interface Strategy {
  name: string
  /** How this bet follows from the idea, in a sentence. */
  why: string
  spec: Spec | InplaySpec
  /** What past games say. Null when the database did not answer in time. */
  past: Past | null
}

type Untested = Omit<Strategy, 'past'>
type Cleaned = { spec: Spec | InplaySpec | null; error: string | null }

// ── what an agent can run ───────────────────────────────────────────────────

/** The seasons our past games cover, by the year each one starts. */
const PAST_SEASONS = [2012, 2025]

const FIELDS = new Set(['market', 'side', 'leagues', 'fav_status', 'team', 'home_team', 'away_team', 'season_start', ...BOUNDS])

const no = (error: string): Cleaned => ({ spec: null, error })

/** Anything → a rule before kick-off that runs exactly as it reads. What is said and
 *  not understood is refused, because leaving it out would run a wider rule. */
function cleanPrematch(input: object): Cleaned {
  const s: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(input)) if (v != null && v !== '') s[k] = v
  if (!SIDES[String(s.market)]?.includes(String(s.side))) return no(`No agent bets ${s.market} ${s.side} before kick-off.`)

  // A rule that says which end it backs has already said where "the team" plays.
  if (s.side === 'home' || s.side === 'away') {
    const other = s.side === 'home' ? 'away' : 'home'
    for (const k of Object.keys(s)) {
      const to: string = k.replace(/^team(?=_|$)/, s.side).replace(/^opp(?=_)/, other)
      const key = k === 'team' ? `${to}_team` : to
      if (key === k) continue
      if (key in s) return no(`Both ${k} and ${key}.`)
      s[key] = s[k]
      delete s[k]
    }
  }
  for (const k of Object.keys(s)) if (!FIELDS.has(k)) return no(`An agent cannot read "${k}" before kick-off.`)

  for (const k of [...BOUNDS, 'season_start']) {
    const v = s[k]
    if (v === undefined) continue
    if (typeof v !== 'number' || !Number.isFinite(v)) return no(`"${k}" has to be a number.`)
    // The SQL reads these as whole numbers.
    if (/rest_days|form_pts5|season/.test(k) && !Number.isInteger(v)) return no(`"${k}" has to be a whole number.`)
    if (/^odds_/.test(k)) {
      if (v === 0) delete s[k]
      else if (v <= 1) return no(`"${k}" has to be decimal odds.`)
    }
    // A longer run than we count reads as the longest one.
    if (/_run_min$/.test(k)) s[k] = Math.min(v, RUN_CAP)
  }
  for (const k of BOUNDS) {
    const [lo, hi] = [s[k], s[k.replace(/_min$/, '_max')]]
    if (typeof lo === 'number' && typeof hi === 'number' && lo > hi) return no(`"${k}" is above its own limit.`)
  }

  let leagues: string[] | null = null
  if (s.leagues !== undefined) {
    const asked = Array.isArray(s.leagues) ? s.leagues : [s.leagues]
    if (asked.length) leagues = LEAGUES.map((l) => l.code as string).filter((c) => asked.includes(c))
    if (leagues && !leagues.length) return no('No agent can bet in that league.')
  }
  const at = new Set<string>()
  for (const k of ['team', 'home_team', 'away_team']) {
    if (s[k] === undefined) continue
    const found = findClub(String(s[k]), leagues) ?? findClub(String(s[k]))
    if (!found) return no(`${s[k]} is not a club an agent can follow this season.`)
    s[k] = found.club
    at.add(found.league)
  }
  if (at.size > 1) return no('Those clubs do not play each other.')
  if (at.size) leagues = Array.from(at)
  if (s.market === 'ou25' && leagues) {
    leagues = leagues.filter((c) => !NO_OU_LEAGUES.has(c))
    if (!leagues.length) return no('We hold no Over/Under prices for that league.')
  }

  if (s.fav_status !== undefined) {
    if (s.fav_status !== 'favorite' && s.fav_status !== 'underdog') return no(`An agent cannot read fav_status "${s.fav_status}".`)
    if (!['home', 'away', 'team'].includes(String(s.side))) return no('Only a bet on a team can ask for the favourite.')
  }
  if (typeof s.season_start === 'number') {
    if (s.season_start > PAST_SEASONS[1]) delete s.season_start
    else s.season_start = Math.max(s.season_start, PAST_SEASONS[0])
  }

  const spec = { fav_status: null, home_team: null, away_team: null, ...s, leagues } as unknown as Spec
  const named = isRelative(spec) || !Object.keys(s).some((k) => /^(team|opp)_/.test(k))
  if (!named || !namesItsTeam(spec)) return no('This rule needs to say which team: a club, the favourite or the underdog.')
  if (spec.team && (spec.home_team || spec.away_team)) return no('A club home or away, or a club at one end: not both.')
  return { spec, error: null }
}

export function cleanStrategy(input: unknown): Cleaned {
  if (!input || typeof input !== 'object') return no('Not a strategy.')
  return isInplaySpec(input) ? cleanInplay(input, LEAGUE_CODES, findClub) : cleanPrematch(input)
}

// ── an idea ─────────────────────────────────────────────────────────────────

export type Written =
  | { possible: true; note: string; strategies: Untested[] }
  | { possible: false; reason: string; suggestion: string }

const text = (v: unknown, max: number) => (typeof v === 'string' ? v.trim().replace(/\s+/g, ' ').slice(0, max) : '')

/** The model's reply, or null when there is no strategy in it that can run. */
function read(reply: unknown): Written | null {
  const r = (reply ?? {}) as Record<string, unknown>
  if (r.possible === false) return { possible: false, reason: text(r.reason, 300), suggestion: text(r.suggestion, 300) }

  const strategies: Untested[] = []
  for (const row of Array.isArray(r.strategies) ? r.strategies.slice(0, MAX_STRATEGIES) : []) {
    const live = row?.kind === 'live'
    const said = { ...row?.spec, ...(live && { kind: 'inplay' }) }
    // The two languages spell it differently, and a reader mixes them up.
    if (live && said.team === 'favorite') said.team = 'favourite'
    if (!live && said.fav_status === 'favourite') said.fav_status = 'favorite'
    const { spec, error } = cleanStrategy(said)
    const name = text(row?.name, 60)
    if (!spec || !name) {
      console.warn('strategy left out:', error ?? 'no name', JSON.stringify(row).slice(0, 400))
    } else if (!strategies.some((x) => specKey(x.spec) === specKey(spec))) {
      strategies.push({ name, why: text(row.why, 240), spec })
    }
  }
  return strategies.length ? { possible: true, note: text(r.note, 300), strategies } : null
}

export function writeStrategies(idea: string): Promise<Written> {
  return askJson(STRATEGY_PROMPT, `What they wrote: "${idea}"`, read)
}

/** Longest wait for past games, for all the strategies together. They are a help to
 *  choose, so a slow database costs the numbers and not the strategies. */
const PAST_WAIT_MS = 12_000

export function withPast(strategies: Untested[]): Promise<Strategy[]> {
  return Promise.all(strategies.map(async (s) => ({ ...s, past: await within(pastOfCached(s.spec), PAST_WAIT_MS) })))
}

// ── no idea: "Just make me money" ───────────────────────────────────────────

/** What we offer someone with no idea of their own: rules that did best in our past games
 *  at Pinnacle's close (agent/close_history_scan.py, docs/research_log.md), and whose
 *  prices also moved their way before kick-off, which is the page's own test for luck.
 *  Picked for their past, so expect less from here; the page says so. */
const OURS: { name: string; why: string; spec: Partial<Spec> }[] = [
  {
    name: 'Serie A away wins',
    why: 'In Italy, away teams at these odds have won more often than their price says.',
    spec: { market: '1x2', side: 'away', leagues: ['ITA-SA'], odds_min: 1.7, odds_max: 2.3 },
  },
  {
    name: 'Atlético Madrid at home',
    why: 'As favourites in their own stadium, they have won more often than their price says.',
    spec: { market: '1x2', side: 'home', leagues: ['ESP-LL'], home_team: 'Atlético Madrid', odds_max: 2 },
  },
  {
    name: 'La Liga home favourites',
    why: 'In Spain, strong favourites at home have won more often than their price says.',
    spec: { market: '1x2', side: 'home', leagues: ['ESP-LL'], odds_min: 1.3, odds_max: 1.5 },
  },
  {
    name: 'Galatasaray at home',
    why: 'As favourites in their own stadium, they have won more often than their price says.',
    spec: { market: '1x2', side: 'home', leagues: ['TUR-SL'], home_team: 'Galatasaray', odds_max: 2 },
  },
  {
    name: 'Serie B draws',
    why: 'In Italy’s second division, draws at these odds have come in more often than their price says.',
    spec: { market: '1x2', side: 'draw', leagues: ['ITA-SB'], odds_min: 2.7, odds_max: 3.3 },
  },
]

/** A club that went down since this was written drops out by itself. */
export function ourStrategies(): Promise<Strategy[]> {
  return withPast(OURS.flatMap(({ spec: raw, ...s }) => {
    const { spec } = cleanStrategy(raw)
    return spec ? [{ ...s, spec }] : []
  }))
}
