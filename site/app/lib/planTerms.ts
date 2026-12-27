/** The terms of each plan that a page also has to PRINT.
 *
 *  Split out of plan.ts because plan.ts talks to Postgres, and a client page
 *  that imported it for one constant would drag the driver into its bundle.
 *  The pricing page used to keep its own copy of the price for that reason —
 *  two numbers that nothing kept equal. Now there is one of each.
 */

/** The one metered thing: turning an idea in someone's own words into agents,
 *  which costs a Claude call. Still keyed 'lab' — `usage_events.feature` holds that
 *  string, and renaming it would quietly reset everyone's day. The Wallet's
 *  meter went with the Wallet (2026-10-28). */
export type MeteredFeature = 'lab'

/** What a free account gets per day, per feature. */
export const FREE_DAILY_LIMIT: Record<MeteredFeature, number> = {
  lab: 3,
}

/** How many agents a plan may keep and run at once — copies included. The
 *  operator's account is unlimited. Here rather than in lib/agents because the
 *  pricing page prints them, and lib/agents talks to Postgres.
 *
 *  One idea becomes up to five agents (MAX_STRATEGIES), and a free account can run
 *  all five: running them together is what the product is for. */
export const AGENT_LIMITS: Record<'free' | 'pro', { saved: number; running: number }> = {
  free: { saved: 5, running: 5 },
  pro: { saved: 50, running: 10 },
}

/** Price, in one place, so the pricing page and Stripe cannot drift apart. */
export const PRICING = {
  monthlyUsd: 19,
  yearlyUsd: 190,
  /** Two months free, stated rather than left for the reader to work out. */
  yearlySavingUsd: 19 * 12 - 190,
} as const

/** Whose midnight ends a free day.
 *
 *  US Eastern since 2026-09-13; it was UTC. The customer this site is built
 *  for is in the US, and "resets at 00:00 UTC" is 8 PM in New York — the
 *  evening of the day it claims to be ending.
 *
 *  It needed no migration: `usage_events` stores instants, and a day is a
 *  window over them, so only where the window opens moved. The one side
 *  effect is on the switch day, which can hand back up to four hours of uses
 *  someone had already spent — and on 2026-09-13 the table had no rows. */
export const QUOTA_TZ = 'America/New_York'
export const QUOTA_RESET_TEXT = 'midnight ET'
