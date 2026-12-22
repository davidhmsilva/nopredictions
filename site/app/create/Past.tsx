'use client'

/** What past games say about a strategy, for someone who bets rather than someone who
 *  reads p-values: the answer in a line beside the choice, everything behind it one
 *  fold down. The answer is computed FROM those numbers, so folding them hides nothing.
 */

import { seasonName, type BacktestStats } from '../lib/backtest'
import { dateText, oddsText, useOddsFormat } from '../lib/display'
import type { Past, PastBets } from '../lib/labRun'
import { pastLine, yearsText } from '../lib/strategyText'

/** The verdict in a bettor's words. Same inputs as `verdict()` in lib/backtest
 *  plus the closing-line value, which that function does not read — and rule 5
 *  of this project says money made without the price moving your way is
 *  probably luck, so the plain verdict has to. */
function plainVerdict(s: BacktestStats, code: string): { label: string; line: string } {
  if (code === 'NO_MATCHES') {
    return { label: 'No games fit this', line: 'Nothing in 14 seasons matches every condition, so expect it to bet rarely or never.' }
  }
  if (code === 'INSUFFICIENT_SAMPLE') {
    return {
      label: 'Too few games to tell',
      line: `${s.n} bets is not enough to separate a pattern from a good run. We want 200 before saying anything.`,
    }
  }
  if (code === 'EDGE_FOUND') {
    if (s.clvPct == null) {
      return {
        label: 'Made money — not proven yet',
        line: 'It beat the closing price over enough games to matter. There is no opening price here to check whether the market agreed.',
      }
    }
    if (s.clvPct <= 0) {
      return {
        label: 'Made money, but it looks like luck',
        line: 'It finished up, but the odds did not move its way between open and close. When the market never agrees, a profit is usually a kind sample.',
      }
    }
    return {
      label: 'Made money, and the market agreed',
      line: 'It beat the closing price over enough games to matter, and the odds tended to shorten after you would have bet. Worth tracking on new games.',
    }
  }
  if (code === 'SIGNIFICANTLY_NEGATIVE') {
    return {
      label: 'Loses money, steadily',
      line: 'Over this many bets, that is not bad luck. Betting the opposite is not a fix: the bookmaker’s margin cuts both ways.',
    }
  }
  return s.yieldPct > 0
    ? { label: 'Slightly up, within luck', line: 'A small profit, but well inside what chance produces over this many bets.' }
    : { label: 'The market already prices this', line: 'The result is about what the bookmaker’s margin costs. Nothing here beats the price.' }
}

function units(x: number, dp = 1): string {
  return `${x >= 0 ? '+' : '−'}${Math.abs(x).toFixed(dp)}`
}

function Curve({ monthly }: { monthly: { month: string; pnl: number }[] }) {
  if (monthly.length < 2) return null
  const W = 640
  const H = 150
  const PAD = 6
  let cum = 0
  const pts = monthly.map((m) => (cum += m.pnl))
  const min = Math.min(0, ...pts)
  const max = Math.max(0, ...pts)
  const range = max - min || 1
  const x = (i: number) => PAD + (i / (pts.length - 1)) * (W - 2 * PAD)
  const y = (v: number) => PAD + (1 - (v - min) / range) * (H - 2 * PAD)
  const line = pts.map((v, i) => `${i === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')
  const area = `${line} L${x(pts.length - 1).toFixed(1)},${y(0).toFixed(1)} L${x(0).toFixed(1)},${y(0).toFixed(1)} Z`
  return (
    <figure className="lr-curve">
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-label="Running profit, month by month">
        <path d={area} className="lr-curve-area" />
        <line x1={PAD} y1={y(0)} x2={W - PAD} y2={y(0)} className="lr-curve-zero" />
        <path d={line} className="lr-curve-line" />
      </svg>
      <figcaption>
        <span>{monthly[0].month.slice(0, 4)}</span>
        <span>Running profit, 1 unit a bet</span>
        <span>{monthly[monthly.length - 1].month.slice(0, 4)}</span>
      </figcaption>
    </figure>
  )
}

/** The numbers behind the answer, folded. */
function Details({ past, leagues }: { past: PastBets; leagues: string[] | null }) {
  const fmt = useOddsFormat()
  const { stats: s, seasons } = past
  const best = seasons.reduce((a, b) => (b.pnl > a.pnl ? b : a))
  return (
    <details className="cr-more">
      <summary>See its past bets</summary>

      <Curve monthly={past.monthly} />

      <dl className="lr-facts">
        <div>
          <dt>Won</dt>
          <dd className="np-num">
            {s.wins.toLocaleString('en-US')} of {s.n.toLocaleString('en-US')} ({s.hitRatePct.toFixed(0)}%)
          </dd>
        </div>
        <div>
          <dt>Average odds</dt>
          <dd className="np-num">{oddsText(s.avgOdds, fmt)}</dd>
        </div>
        {seasons.length > 1 && (
          <div>
            <dt>Best season</dt>
            <dd className="np-num">
              {seasonName(best.season, leagues)} · {units(best.pnl)}
            </dd>
          </div>
        )}
        <div>
          <dt>Worst run</dt>
          <dd className="np-num">−{s.maxDrawdown.toFixed(1)} units</dd>
        </div>
      </dl>

      {past.recent.length > 0 && (
        <div className="lr-recent">
          <h3>The last bets it would have made</h3>
          <ul>
            {past.recent.map((b, i) => (
              <li key={i}>
                <span className="lr-recent-when">{dateText(new Date(b.kickoff), true)}</span>
                <span className="lr-recent-game">
                  {b.home}{' '}
                  <b className="np-num">
                    {b.home_score ?? '–'}–{b.away_score ?? '–'}
                  </b>{' '}
                  {b.away}
                  <em>{b.league}</em>
                </span>
                <span className="lr-recent-odds np-num">{oddsText(b.odds, fmt)}</span>
                <span className={`lr-recent-res np-num${b.won ? ' is-won' : ''}`}>
                  {b.won ? `Won ${units(b.pnl, 2)}` : 'Lost −1'}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <dl className="lr-stats">
        <div>
          <dt>Return per bet, with its range</dt>
          <dd className="np-num">
            {units(s.yieldPct, 2)}% ± {s.ci95Pct.toFixed(2)}
          </dd>
          <p>95 times in 100, the true return sits inside this range. If the range crosses zero, so might the strategy.</p>
        </div>
        <div>
          <dt>How often luck alone does this</dt>
          <dd className="np-num">{s.pValue != null ? `${(s.pValue * 100).toFixed(1)}%` : '—'}</dd>
          <p>How often a strategy with no edge at all would land this far from zero (the p-value). Under 5% is the usual bar.</p>
        </div>
        <div>
          <dt>Did the odds move its way?</dt>
          <dd className="np-num">{s.clvPct != null ? `${units(s.clvPct, 2)}%` : 'Not measured'}</dd>
          <p>
            {s.clvPct != null
              ? `Average move from the opening price to the close. Bettors who really have an edge usually see the price shorten after they bet.${s.nOpen < s.n ? ` Measured on the ${s.nOpen.toLocaleString('en-US')} of these bets that have an opening price.` : ''}`
              : 'We hold no opening price for these games, so the move cannot be measured.'}
          </p>
        </div>
      </dl>

      {seasons.length > 1 && (
        <div className="lr-block">
          <h3>Season by season</h3>
          <div className="lr-table-wrap">
            <table className="lr-table">
              <thead>
                <tr>
                  <th>Season</th>
                  <th className="num">Bets</th>
                  <th className="num">Won</th>
                  <th className="num">Profit</th>
                  <th className="num">Per bet</th>
                </tr>
              </thead>
              <tbody>
                {seasons.map((row) => (
                  <tr key={row.season}>
                    <td>{seasonName(row.season, leagues)}</td>
                    <td className="num np-num">{row.n.toLocaleString('en-US')}</td>
                    <td className="num np-num">{((row.wins / row.n) * 100).toFixed(0)}%</td>
                    <td className="num np-num">{units(row.pnl)}</td>
                    <td className="num np-num">{units((row.pnl / row.n) * 100)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <ul className="lr-notes">
        {past.notes.map((n) => (
          <li key={n}>{n}</li>
        ))}
      </ul>
    </details>
  )
}

/** The answer: what it would have made, or why nobody can say. */
export function PastSays({ past, leagues }: { past: Past | null; leagues: string[] | null }) {
  const fmt = useOddsFormat()
  if (!past) return <>Past games did not load just now. You can still run it.</>
  if (past.kind !== 'bets') return <>{pastLine(past, (d) => oddsText(d, fmt))}</>
  const s = past.stats
  const v = plainVerdict(s, past.verdict.code)
  return (
    <>
      <b>{v.label}.</b>{' '}
      {s.n > 0 && (
        <span className="np-num">
          {units(s.pnl)} units over {s.n.toLocaleString('en-US')} bets, {yearsText(s.firstMatch, s.lastMatch)} (
          {units(s.yieldPct)}% a bet).
        </span>
      )}{' '}
      {v.line}
      {s.n > 0 && <Details past={past} leagues={leagues} />}
    </>
  )
}
