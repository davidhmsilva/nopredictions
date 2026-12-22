'use client'

/** An agent's strategy as people read it: on Create before it runs, on the
 *  agent's page after, and on the Marketplace before anyone copies it.
 *
 *  Both kinds are written from the SPEC the runner reads (describeSpec for a
 *  pre-match rule, describeInplay for a live one), so the words on the page
 *  and the agent's behaviour cannot drift apart.
 */

import type { Spec } from '../lib/backtest'
import { oddsText, useOddsFormat } from '../lib/display'
import { describeInplay, inplayBuyText, isInplaySpec, type InplaySpec } from '../lib/inplaySpec'
import { describeSpec } from '../lib/strategyText'

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

export function Row({ k, children }: { k: string; children: React.ReactNode }) {
  return (
    <div className="st-row">
      <dt>{k}</dt>
      <dd>{children}</dd>
    </div>
  )
}

function Conditions({ lines, none }: { lines: string[]; none: string }) {
  if (!lines.length) return <>{none}</>
  return (
    <ul className="st-when">
      {lines.map((l, i) => (
        <li key={i}>{cap(l)}</li>
      ))}
    </ul>
  )
}

/** What it bets on, when, and where. `children` are more rows under them. */
export function StrategyRows({ spec, children }: { spec: Spec | InplaySpec; children?: React.ReactNode }) {
  const fmt = useOddsFormat()

  if (isInplaySpec(spec)) {
    const r = describeInplay(spec)
    return (
      <dl className="st-rows">
        <Row k="Buys">{cap(inplayBuyText(spec))}, during the match</Row>
        <Row k="When">
          <Conditions lines={r.entry} none="Any live match" />
        </Row>
        <Row k="Gets out">{r.exit}</Row>
        {children}
      </dl>
    )
  }

  const t = describeSpec(spec, (d) => oddsText(d, fmt))
  return (
    <dl className="st-rows">
      <Row k="Bets on">{t.bet}</Row>
      <Row k="When">
        <Conditions lines={t.when} none="Every game — no other condition" />
      </Row>
      <Row k="Where">{t.where}</Row>
      {children}
    </dl>
  )
}

export function StrategyCard({ spec }: { spec: Spec | InplaySpec }) {
  return (
    <section className="st-card" aria-label="The strategy">
      <div className="st-label">The strategy</div>
      <StrategyRows spec={spec}>
        <Row k="How">
          {isInplaySpec(spec)
            ? 'One paper bet of 1 unit per match, at Polymarket’s price, from the moment it runs.'
            : 'One paper bet of 1 unit per game, on Polymarket, in the 45 minutes before kick-off, at the price on offer.'}
        </Row>
      </StrategyRows>
    </section>
  )
}
