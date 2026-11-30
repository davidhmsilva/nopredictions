'use client'

/** One agent: a hero with what it is and its controls, the tiles, the curve,
 *  the strategy, the trades. Presentational — the page fetches and acts, this
 *  draws.
 *
 *  Two modes. 'owner' is /agent/<id>: run, pause, publish, rename, archive.
 *  'public' is /marketplace/<id>: the same page with the author's name and a
 *  Copy button where the controls were, and nothing that only the owner may
 *  change. */

import Link from 'next/link'
import { useState, type FormEvent } from 'react'
import type { AgentDetail, AgentLearning, AgentOrder, AgentSummary, DriftPosition, LearningArm, VenueRecord } from '../lib/agents'
import { dateText, dayTimeText, oddsText, useOddsFormat } from '../lib/display'
import { EquityChart, StatusBadge, ago, pct, pickOf, settledOf, sinceText, tone, units } from './parts'
import { StrategyCard } from '../components/StrategyCard'

/** Any verdict needs this many settled bets (CLAUDE.md, rule 4). */
const VERDICT_N = 200

const RESULT: Record<string, { label: string; cls: string }> = {
  won: { label: 'WON', cls: 'is-good' },
  lost: { label: 'LOST', cls: 'is-live' },
  void: { label: 'VOID', cls: '' },
}

const ORDER: Record<AgentOrder['status'], { label: string; cls: string }> = {
  resting: { label: 'WAITING', cls: 'is-info' },
  filled: { label: 'FILLED', cls: 'is-good' },
  expired: { label: 'NOT FILLED', cls: '' },
  cancelled: { label: 'CANCELLED', cls: '' },
}

/** What the review may take off an approach's tab besides a sport. */
const SEGMENT: Record<string, string> = {
  'phase:live': 'in-play bets',
  'phase:pre': 'pre-match bets',
  'phase:post': 'after-the-whistle bets',
}

const ARM_MODE: Record<LearningArm['mode'], { label: string; cls: string }> = {
  active: { label: 'TRADING', cls: 'is-good' },
  shadow: { label: 'WATCHING', cls: 'is-info' },
  stopped: { label: 'STOPPED', cls: '' },
}

/** A learning agent (the Price Reader, db/089): the ways it reads a price, how
 *  each is doing, and what its daily review last decided. Watched approaches
 *  are priced and settled like bets but never reach the tab, so their numbers
 *  are here and nowhere else. */
function Learning({ learning }: { learning: AgentLearning }) {
  const [latest, ...earlier] = learning.reviews
  return (
    <section className="gc-section">
      <h2 className="gc-h2">How it is learning</h2>
      <p className="gc-quiet">
        It reads what the market is doing, never the score: how much money goes on each side, how many
        different people back the same thing, the biggest bets, odds drifting over the hour and the day,
        moves nobody paid for, and where the price sits. Each way of reading it is an approach with its own
        record, and each has two variants it watches without betting. Every morning it reviews its own
        bets: an approach that is clearly losing stops trading and is only watched; a variant clearly better
        on the same days takes over; one that was only watched starts trading if it earns it. Watched bets
        are priced and settled like real ones, but never reach the tab above.
      </p>
      {latest ? (
        <>
          <p className="ag-note">
            <b>Review of {dateText(new Date(`${latest.review_date}T12:00:00Z`))}</b>
          </p>
          <p className="gc-quiet" style={{ whiteSpace: 'pre-line', marginTop: 6 }}>{latest.summary}</p>
        </>
      ) : (
        <p className="ag-note">The first review runs at 06:00 UTC, once its first bets have settled.</p>
      )}
      <div className="sc-table-wrap" style={{ marginTop: 12 }}>
        <table className="sc-table">
          <thead>
            <tr>
              <th>Approach</th>
              <th className="ag-c-status">Now</th>
              <th className="ag-c-num">Settled</th>
              <th className="ag-c-num ag-hide-m">Open</th>
              <th className="ag-c-num">P&amp;L</th>
              <th className="ag-c-num">Yield</th>
              <th className="ag-c-num ag-hide-m">CLV</th>
            </tr>
          </thead>
          <tbody>
            {learning.arms.map((r) => {
              const m = ARM_MODE[r.mode] ?? ARM_MODE.stopped
              const y = r.staked > 0 ? (r.pl / r.staked) * 100 : null
              const variant = r.key !== r.base_key
              return (
                <tr key={r.key}>
                  <td>
                    <span className="ag-t-pick" style={variant ? { fontWeight: 400, paddingLeft: 12 } : undefined}>
                      {r.label}
                    </span>
                    {(r.excluded_sports?.length ?? 0) > 0 && (
                      <span className="ag-t-event">
                        Not booking: {r.excluded_sports.map((x) => SEGMENT[x] ?? x).join(', ')}
                      </span>
                    )}
                    {r.note && r.note.includes(':') && /^\d{4}-/.test(r.note) && (
                      <span className="ag-t-event">{r.note}</span>
                    )}
                  </td>
                  <td className="ag-c-status"><span className={`np-badge ${m.cls}`}>{m.label}</span></td>
                  <td className="ag-c-num np-num">{r.n}</td>
                  <td className="ag-c-num ag-hide-m np-num">{r.n_open}</td>
                  <td className={`ag-c-num np-num ${tone(r.n ? r.pl : null)}`}>{r.n ? units(r.pl) : '—'}</td>
                  <td className={`ag-c-num np-num ${tone(y)}`}>{y != null ? pct(y) : '—'}</td>
                  <td className={`ag-c-num ag-hide-m np-num ${tone(r.clv)}`}>{r.clv != null ? pct(r.clv * 100, 2) : '—'}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="ag-note">
        Settled counts every bet of an approach, on the tab or watched. Under {VERDICT_N} settled bets an
        approach has a record, not a result. CLV is the move from the price it paid to the market&apos;s price at
        the start, for bets placed before it.
      </p>
      {earlier.length > 0 && (
        <details style={{ marginTop: 12 }}>
          <summary className="ag-note" style={{ cursor: 'pointer' }}>Earlier reviews</summary>
          {earlier.map((r) => (
            <div key={r.review_date} style={{ marginTop: 10 }}>
              <p className="ag-note"><b>{dateText(new Date(`${r.review_date}T12:00:00Z`))}</b></p>
              <p className="gc-quiet" style={{ whiteSpace: 'pre-line' }}>{r.summary}</p>
            </div>
          ))}
        </details>
      )}
    </section>
  )
}

/** A maker agent's bids: the price it asked for, the market's price when it
 *  asked, where it thought the price would close, and where it did close. */
function Bids({ orders }: { orders: AgentOrder[] }) {
  const fmt = useOddsFormat()
  const odds = (p: number | null) => oddsText(p != null && p > 0 ? 1 / p : null, fmt)
  return (
    <section className="gc-section">
      <h2 className="gc-h2">Bids</h2>
      <p className="gc-quiet">
        This agent does not take the price on offer. It posts its own, a day before kick-off, where it
        expects the market to close shorter, and waits. A bid becomes a bet only if someone sells at that
        price. Bids that never fill are kept: comparing them with the ones that did shows whether fills
        arrive when the forecast is wrong.
      </p>
      <div className="sc-table-wrap">
        <table className="sc-table">
          <thead>
            <tr>
              <th className="ag-c-placed">Posted</th>
              <th>Bid</th>
              <th className="ag-c-num">Our odds</th>
              <th className="ag-c-num ag-hide-m">Market</th>
              <th className="ag-c-num ag-hide-m">Forecast close</th>
              <th className="ag-c-num ag-hide-m">Closed</th>
              <th className="ag-c-status">Status</th>
            </tr>
          </thead>
          <tbody>
            {orders.map((o) => {
              const st = ORDER[o.status]
              const won = o.payout == null ? null : o.payout >= 1 ? 'won' : o.payout <= 0 ? 'lost' : 'void'
              return (
                <tr key={o.id}>
                  <td className="ag-c-placed np-num">
                    {dayTimeText(new Date(o.created_at))}
                    <span className="ag-row-sub">kick-off {dayTimeText(new Date(o.kickoff))}</span>
                  </td>
                  <td>
                    <span className="ag-t-pick">{o.team ? `${o.team} to win` : 'To win'}</span>
                    {o.title && <span className="ag-t-event">{o.title}</span>}
                  </td>
                  <td className="ag-c-num np-num">{odds(o.bid_price)}</td>
                  <td className="ag-c-num ag-hide-m np-num">{odds(o.market_mid)}</td>
                  <td className="ag-c-num ag-hide-m np-num">{odds(o.model_q)}</td>
                  <td className="ag-c-num ag-hide-m np-num">{odds(o.close_mid)}</td>
                  <td className="ag-c-status">
                    <span className={`np-badge ${st.cls}`}>{st.label}</span>
                    {won && o.status !== 'filled' && <span className="ag-row-sub">would have {won}</span>}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}

/** Why a drift position closed, said plainly. */
const DRIFT_REASON: Record<string, string> = {
  target: 'hit the +10% target',
  kickoff: 'closed before kick-off',
  stop: 'stopped out',
  kickoff_post: 'force-closed after kick-off',
  kickoff_missed: 'missed its exit window',
  void_women: 'fixture voided',
}

/** The outcome we hold NO on, read out. We bet it would NOT happen. */
function driftPick(p: DriftPosition): string {
  if (p.outcome === 'draw') return 'No draw'
  const team = p.outcome === 'away_win' ? p.away : p.home
  return team ? `${team} not to win` : 'No'
}

/** A drift agent's positions: it buys NO on a longshot a day or two before
 *  kick-off, where the price is still drifting toward fair, and exits before
 *  the match starts — so these are pre-match positions, never held to a
 *  result. */
function Positions({ positions, legacy }: { positions: DriftPosition[]; legacy: number }) {
  const fmt = useOddsFormat()
  const odds = (p: number | null) => oddsText(p != null && p > 0 ? 1 / p : null, fmt)
  return (
    <section className="gc-section">
      <h2 className="gc-h2">Positions</h2>
      <p className="gc-quiet">
        This agent buys the NO side of a longshot a day or two before kick-off, where the price is still
        drifting toward fair, and sells before the match starts. Nothing is ever held to a result — the
        P&amp;L is the price move on the NO side between entry and exit, bought at the ask and sold at the bid.
      </p>
      {legacy > 0 && (
        <p className="ag-note">
          {legacy.toLocaleString('en-US')} earlier positions are not shown and not counted: they were
          booked buying at the bid and selling at the ask, so their profit was the bid–ask spread, not a
          price move. The record starts again from the corrected positions.
        </p>
      )}
      {positions.length === 0 ? (
        <p className="gc-quiet">No corrected positions yet.</p>
      ) : (
      <div className="sc-table-wrap">
        <table className="sc-table">
          <thead>
            <tr>
              <th className="ag-c-placed">Entered</th>
              <th>Position</th>
              <th className="ag-c-num">Entry</th>
              <th className="ag-c-num ag-hide-m">Exit</th>
              <th className="ag-c-status">Result</th>
              <th className="ag-c-num">P&amp;L</th>
            </tr>
          </thead>
          <tbody>
            {positions.map((p) => {
              const r = p.status === 'open'
                ? { label: 'OPEN', cls: 'is-info' }
                : p.pl_units == null || p.pl_units === 0
                  ? { label: 'VOID', cls: '' }
                  : p.pl_units > 0
                    ? { label: 'WON', cls: 'is-good' }
                    : { label: 'LOST', cls: 'is-live' }
              const reason = p.exit_reason ? DRIFT_REASON[p.exit_reason] ?? p.exit_reason.replace(/_/g, ' ') : null
              return (
                <tr key={p.id}>
                  <td className="ag-c-placed np-num">
                    {dayTimeText(new Date(p.entry_at))}
                    {p.kickoff && <span className="ag-row-sub">kick-off {dayTimeText(new Date(p.kickoff))}</span>}
                  </td>
                  <td>
                    <span className="ag-t-pick">{driftPick(p)}</span>
                    {p.home && p.away && <span className="ag-t-event">{p.home} v {p.away}</span>}
                  </td>
                  <td className="ag-c-num np-num">{odds(p.entry_no)}</td>
                  <td className="ag-c-num ag-hide-m np-num">{odds(p.exit_no)}</td>
                  <td className="ag-c-status">
                    <span className={`np-badge ${r.cls}`}>{r.label}</span>
                    {reason && <span className="ag-row-sub">{reason}</span>}
                  </td>
                  <td className={`ag-c-num np-num ${tone(p.pl_units)}`}>{p.pl_units != null ? units(p.pl_units) : '—'}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      )}
    </section>
  )
}

export interface AgentActions {
  busy: boolean
  error: string | null
  onRun: () => void
  onPause: () => void
  onArchive: () => void
  /** Put it on the Marketplace, or take it off. */
  onPublish: (publish: boolean) => void
  onRename: (name: string) => void
}

export type AgentMode = 'owner' | 'public'

function Rename({ name, busy, onSave, onCancel }: {
  name: string
  busy: boolean
  onSave: (name: string) => void
  onCancel: () => void
}) {
  const [v, setV] = useState(name)
  function submit(e: FormEvent) {
    e.preventDefault()
    const t = v.trim()
    if (t && t !== name) onSave(t)
    else onCancel()
  }
  return (
    <form className="ag-rename" onSubmit={submit}>
      <input
        className="np-input"
        value={v}
        maxLength={90}
        onChange={(e) => setV(e.target.value)}
        aria-label="Agent name"
        // eslint-disable-next-line jsx-a11y/no-autofocus
        autoFocus
      />
      <button type="submit" className="np-btn np-btn-primary" disabled={busy || !v.trim()}>Save</button>
      <button type="button" className="np-btn np-btn-ghost" onClick={onCancel}>Cancel</button>
    </form>
  )
}

function Hero({ a, actions, mode, aside }: {
  a: AgentSummary
  actions?: AgentActions
  mode: AgentMode
  aside?: React.ReactNode
}) {
  const [renaming, setRenaming] = useState(false)
  // Only agents built on Create are switched from here; the others run on
  // their own schedule. The page does not say which is which — it just offers
  // the controls that work.
  const controllable = mode === 'owner' && a.source === 'lab' && actions
  const theory = a.theory && a.theory !== a.name ? a.theory : null
  const interp = a.interpretation && a.interpretation !== a.name && a.interpretation !== a.theory ? a.interpretation : null
  // A rule is what the record was earned on, so it is never edited in place: a
  // changed idea is a new agent, starting from these words on Create.
  const variation = a.theory ? `/create?draft=${encodeURIComponent(a.theory.slice(0, 500))}` : null
  const copies = a.copies > 0 ? `copied ${a.copies.toLocaleString('en-US')} time${a.copies === 1 ? '' : 's'}` : null
  return (
    <div className="gc-hero">
      <div className="gc-hero-top">
        <span className="gc-hero-comp">{sinceText(a)}</span>
        <span className="ag-hero-badges">
          {mode === 'owner' && a.is_public && <span className="np-badge is-info">ON THE MARKETPLACE</span>}
          {a.copied_from != null && <span className="np-badge">COPY</span>}
          <StatusBadge a={a} />
        </span>
      </div>
      {renaming && actions ? (
        <Rename
          name={a.name}
          busy={actions.busy}
          onSave={(n) => {
            setRenaming(false)
            actions.onRename(n)
          }}
          onCancel={() => setRenaming(false)}
        />
      ) : (
        <h1 className="ag-hero-name">{a.name}</h1>
      )}
      {(mode === 'public' || a.copied_from != null || copies) && (
        <p className="ag-hero-by">
          {mode === 'public' ? (
            <>by <b>{a.author}</b></>
          ) : a.copied_from != null ? (
            <>
              Copied from{' '}
              {a.copied_from_name ? <Link href={`/marketplace/${a.copied_from}`}>{a.copied_from_name}</Link> : 'the Marketplace'}
            </>
          ) : null}
          {copies && <>{mode === 'public' || a.copied_from != null ? ' · ' : ''}{copies}</>}
        </p>
      )}
      {theory && <p className="ag-hero-theory">&ldquo;{theory}&rdquo;</p>}
      {interp && <p className="ag-hero-theory">Tested as: {interp}</p>}
      <div className="ag-hero-foot">
        <span>
          {a.n_open > 0 ? `${a.n_open} open · ` : ''}Last bet {ago(a.last_bet_at)}
        </span>
        {controllable && (
          <div className="ag-hero-actions">
            {a.run_status === 'running' ? (
              <button className="np-btn" disabled={actions.busy} onClick={actions.onPause}>Pause</button>
            ) : (
              <button
                className="np-btn np-btn-primary"
                disabled={actions.busy || Boolean(a.run_blocker)}
                title={a.run_blocker ?? undefined}
                onClick={actions.onRun}
              >
                Run it
              </button>
            )}
            {/* A copy stays private: the Marketplace credits whoever had the idea. */}
            {a.copied_from == null && (
              <button className="np-btn" disabled={actions.busy} onClick={() => actions.onPublish(!a.is_public)}>
                {a.is_public ? 'Unpublish' : 'Publish'}
              </button>
            )}
            {variation && <Link className="np-btn np-btn-ghost" href={variation}>Build a variation</Link>}
            <button className="np-btn np-btn-ghost" disabled={actions.busy} onClick={() => setRenaming(true)}>Rename</button>
            <button className="np-btn np-btn-ghost" disabled={actions.busy} onClick={actions.onArchive}>Archive</button>
          </div>
        )}
        {mode === 'public' && variation && (
          <Link className="ag-variation" href={variation}>Build your own variation</Link>
        )}
        {mode === 'public' && aside}
      </div>
      {mode === 'owner' && a.is_public && (
        <p className="ag-note">
          On the Marketplace as <b>{a.author}</b>: anyone can read its strategy and its record, and copy it.{' '}
          <Link href={`/marketplace/${a.id}`}>See its public page</Link> ·{' '}
          <Link href="/account">Change your public name</Link>
        </p>
      )}
      {a.run_blocker && <p className="ag-note"><b>Cannot run live yet.</b> {a.run_blocker}</p>}
      {actions?.error && <p className="ag-hero-error">{actions.error}</p>}
    </div>
  )
}

function Tiles({ a }: { a: AgentSummary }) {
  const settled = settledOf(a)
  const hit = settled ? (a.wins / settled) * 100 : null
  return (
    <div className="gc-tiles ag-tiles">
      <div className="gc-tile">
        <span className="gc-tile-k">Settled bets</span>
        <span className="gc-tile-v np-num">{settled}</span>
        <span className="gc-tile-sub">{a.n_open > 0 ? `${a.n_open} open` : 'none open'}</span>
      </div>
      <div className="gc-tile">
        <span className="gc-tile-k">Record</span>
        <span className="gc-tile-v np-num">{settled ? `${a.wins}–${a.losses}` : '—'}</span>
        <span className="gc-tile-sub">won–lost</span>
        {/* The same two numbers as a length: how much of the record is won.
            Both sides are coloured, so it reads as a record and not as
            progress towards something. */}
        {hit != null && (
          <span className="ag-wl" role="img" aria-label={`${a.wins} won, ${a.losses} lost`}>
            <span className="ag-wl-won" style={{ width: `${hit}%` }} />
          </span>
        )}
      </div>
      <div className="gc-tile">
        <span className="gc-tile-k">Win rate</span>
        <span className="gc-tile-v np-num">{hit != null ? `${hit.toFixed(1)}%` : '—'}</span>
        <span className="gc-tile-sub">{settled ? `${a.wins} of ${settled}` : '—'}</span>
      </div>
      <div className="gc-tile">
        <span className="gc-tile-k">P&amp;L</span>
        <span className={`gc-tile-v np-num ${tone(settled ? a.pl_units : null)}`}>{settled ? units(a.pl_units) : '—'}</span>
        <span className="gc-tile-sub">{settled ? `on ${a.staked.toFixed(0)}u staked` : '—'}</span>
      </div>
      <div className="gc-tile">
        <span className="gc-tile-k">Yield</span>
        <span className={`gc-tile-v np-num ${tone(a.yield_pct)}`}>{a.yield_pct != null ? pct(a.yield_pct) : '—'}</span>
        <span className="gc-tile-sub">profit ÷ staked</span>
      </div>
      <div className="gc-tile">
        <span className="gc-tile-k">CLV</span>
        <span className={`gc-tile-v np-num ${tone(a.avg_clv)}`}>{a.avg_clv != null ? pct(a.avg_clv * 100) : '—'}</span>
        <span className="gc-tile-sub">{a.avg_clv != null ? 'vs the closing price' : 'not measured'}</span>
      </div>
    </div>
  )
}

const VENUE_NAME: Record<string, string> = {
  polymarket_us: 'Polymarket US',
  polymarket: 'Polymarket (international)',
}

/** The record in two parts when it spans the move to Polymarket US (2026-11-30):
 *  two exchanges, two sets of prices, so neither part is allowed to pass for the
 *  other. The tiles and the curve above still count both. */
function Venues({ venues }: { venues: VenueRecord[] }) {
  if (venues.length < 2) return null
  return (
    <section className="gc-section">
      <h2 className="gc-h2">Where it traded</h2>
      <div className="sc-table-wrap">
        <table className="sc-table">
          <thead>
            <tr>
              <th>Market</th>
              <th className="ag-hide-m">From</th>
              <th className="ag-c-num">Bets</th>
              <th className="ag-c-num">Settled</th>
              <th className="ag-c-num">Won</th>
              <th className="ag-c-num">P&amp;L</th>
            </tr>
          </thead>
          <tbody>
            {venues.map((v) => (
              <tr key={v.venue}>
                <td><span className="ag-t-pick">{VENUE_NAME[v.venue] ?? v.venue}</span></td>
                <td className="ag-hide-m np-num">
                  {dateText(new Date(v.first))} – {v.venue === 'polymarket_us' ? 'now' : dateText(new Date(v.last))}
                </td>
                <td className="ag-c-num np-num">{v.bets.toLocaleString('en-US')}</td>
                <td className="ag-c-num np-num">{v.settled.toLocaleString('en-US')}</td>
                <td className="ag-c-num np-num">{v.wins.toLocaleString('en-US')}</td>
                <td className={`ag-c-num np-num ${tone(v.pl)}`}>{units(v.pl)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="ag-note">
        Agents trade on Polymarket US since 30 November 2026. Earlier bets were placed at Polymarket
        (international) prices, a different exchange with its own book, so they are kept apart here.
        The tiles and the curve count both.
      </p>
    </section>
  )
}

export function AgentView({
  detail,
  actions,
  mode = 'owner',
  aside,
}: {
  detail: AgentDetail
  actions?: AgentActions
  mode?: AgentMode
  /** Public mode: what sits where the owner's controls would (the Copy button). */
  aside?: React.ReactNode
}) {
  const fmt = useOddsFormat()
  const { agent: a, trades, curve, positions } = detail
  const venues = detail.venues ?? []
  const mixed = venues.length > 1
  const isDriftDetail = (positions?.length ?? 0) > 0 || (detail.legacy_positions ?? 0) > 0
  const settled = settledOf(a)
  const bt = a.backtest

  return (
    <>
      {mode === 'public' ? (
        <Link href="/marketplace" className="ag-back">← Marketplace</Link>
      ) : (
        <Link href="/agent" className="ag-back">← Your agents</Link>
      )}
      <Hero a={a} actions={actions} mode={mode} aside={aside} />

      <section className="gc-section">
        <Tiles a={a} />
        {settled > 0 && settled < VERDICT_N && (
          <p className="ag-note">
            {settled} of the {VERDICT_N} settled bets a verdict needs — until then this is a record,
            not a result. A run of wins or losses this short is mostly the draw.
          </p>
        )}
      </section>

      <section className="gc-section">
        <h2 className="gc-h2">Profit and loss</h2>
        <EquityChart curve={curve} />
      </section>

      <Venues venues={venues} />

      {a.spec && (
        <section className="gc-section">
          <StrategyCard spec={a.spec} />
        </section>
      )}

      {bt && (
        <section className="gc-section">
          <h2 className="gc-h2">What history said</h2>
          <p className="gc-quiet">
            {bt.stats.n > 0 ? (
              <>
                Replayed over past seasons before it was saved:{' '}
                <span className="np-num">{bt.stats.n.toLocaleString('en-US')}</span> bets, yield{' '}
                <span className={`np-num ${tone(bt.stats.yieldPct)}`}>{pct(bt.stats.yieldPct, 2)}</span> ±
                <span className="np-num">{bt.stats.ci95Pct.toFixed(2)}</span>
                {bt.stats.clvPct != null && (
                  <>
                    , CLV <span className="np-num">{pct(bt.stats.clvPct, 2)}</span>
                  </>
                )}{' '}
                — <b>{bt.verdict.label}</b>. The record above is the forward test: the same rule on
                games that had not been played when it was saved.
              </>
            ) : (
              'No past game fitted this rule, so its only test is the record above.'
            )}
          </p>
        </section>
      )}

      {detail.learning && <Learning learning={detail.learning} />}

      {detail.orders?.length > 0 && <Bids orders={detail.orders} />}

      {isDriftDetail && <Positions positions={positions} legacy={detail.legacy_positions ?? 0} />}

      {!isDriftDetail && (
      <section className="gc-section">
        <h2 className="gc-h2">Bets</h2>
        {trades.length === 0 ? (
          <p className="gc-quiet">
            {a.run_status === 'running'
              ? 'Running — no game has fitted the rule yet.'
              : 'No bets yet.'}
          </p>
        ) : (
          <>
            <div className="sc-table-wrap">
              <table className="sc-table">
                <thead>
                  <tr>
                    <th className="ag-c-placed">Placed</th>
                    <th>Bet</th>
                    <th className="ag-hide-m">At entry</th>
                    <th className="ag-c-num">Odds</th>
                    <th className="ag-c-status">Result</th>
                    <th className="ag-c-num">P&amp;L</th>
                    <th className="ag-c-num ag-hide-m">CLV</th>
                  </tr>
                </thead>
                <tbody>
                  {trades.map((t) => {
                    const { pick, event } = pickOf(t)
                    const r = t.result ? RESULT[t.result] : null
                    const c = t.context
                    const at = c
                      ? [
                          c.entry_minute != null ? `${c.entry_minute}'` : null,
                          c.goals_at_entry != null ? `${c.goals_at_entry} goal${c.goals_at_entry === 1 ? '' : 's'}` : null,
                          c.pressure_index != null ? `pressure ${Math.round(c.pressure_index)}` : null,
                        ].filter(Boolean).join(' · ')
                      : ''
                    return (
                      <tr key={t.id}>
                        <td className="ag-c-placed np-num">
                          {dayTimeText(new Date(t.placed_at))}
                          <span className="ag-row-sub">{dateText(new Date(t.placed_at))}</span>
                        </td>
                        <td>
                          <span className="ag-t-pick">
                            {pick}
                            {t.live_money && (
                              <span className="np-badge is-warn ag-real" title="This bet was placed with real money">REAL</span>
                            )}
                            {mixed && t.venue !== 'polymarket_us' && (
                              <span className="np-badge is-info ag-real" title="Placed at Polymarket (international) prices, before agents moved to Polymarket US">INTL</span>
                            )}
                          </span>
                          {event && <span className="ag-t-event">{event}</span>}
                        </td>
                        <td className="ag-hide-m ag-t-ctx">{at || '—'}</td>
                        <td className="ag-c-num np-num">{oddsText(t.entry_odds, fmt)}</td>
                        <td className="ag-c-status">
                          {r ? <span className={`np-badge ${r.cls}`}>{r.label}</span> : <span className="np-badge is-info">OPEN</span>}
                        </td>
                        <td className={`ag-c-num np-num ${tone(t.pl_units)}`}>{t.pl_units != null ? units(t.pl_units) : '—'}</td>
                        <td className={`ag-c-num ag-hide-m np-num ${tone(t.clv)}`}>{t.clv != null ? pct(t.clv * 100) : '—'}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            {a.n_trades > trades.length && (
              <p className="ag-note">
                The latest {trades.length} of {a.n_trades.toLocaleString('en-US')} bets. The tiles and
                the curve count all of them.
              </p>
            )}
          </>
        )}
      </section>
      )}
    </>
  )
}
