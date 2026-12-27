'use client'

/** The whole product on one page: an idea in, agents out. The home page and /create are
 *  both this.
 *
 *  Someone says what they believe. We write up to five strategies that bet on it, each
 *  with its rule and what past games say, all of them chosen, and they decide which ones
 *  run. Someone with no idea of their own gets ours.
 */

import { useEffect, useRef, useState, type FormEvent } from 'react'
import Link from 'next/link'
import { Row, StrategyRows } from '../components/StrategyCard'
import type { NewAgent } from '../lib/agents'
import { FREE_DAILY_LIMIT } from '../lib/planTerms'
import type { Strategy } from '../lib/strategies'
import { useSession } from '../lib/useSession'
import { PastSays } from './Past'

const MAX_IDEA = 500

/** What we have to say about the idea: one thing at a time. */
type Answer =
  | { is: 'strategies'; idea: string; note: string; strategies: Strategy[] }
  | { is: 'impossible'; reason: string; suggestion: string }
  | { is: 'needs_account'; idea: string }
  | { is: 'running'; agents: NewAgent[] }

const agents = (n: number) => (n === 1 ? '1 agent' : `${n} agents`)

/** Sign-up, and back here with the same idea. No idea means ours. */
function signUp(idea: string): string {
  const back = idea ? `/create?idea=${encodeURIComponent(idea)}` : '/create?money=1'
  return `/login?mode=signup&next=${encodeURIComponent(back)}`
}

async function call(url: string, body?: object) {
  const res = await fetch(
    url,
    body && { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) },
  )
  return { status: res.status, ...(await res.json()) }
}

export function Builder() {
  const { me, refresh } = useSession()
  const [idea, setIdea] = useState('')
  const [busy, setBusy] = useState<'idea' | 'ours' | 'run' | null>(null)
  const [answer, setAnswer] = useState<Answer | null>(null)
  const [left, setLeft] = useState<number[]>([])
  const [problem, setProblem] = useState<{ text: string; upgrade?: boolean } | null>(null)
  const answerRef = useRef<HTMLDivElement>(null)
  const opened = useRef(false)

  useEffect(() => {
    if (answer) answerRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
  }, [answer])

  /** Strategies for an idea, or ours when there is none. */
  async function ask(text: string) {
    if (busy) return
    setBusy(text ? 'idea' : 'ours')
    setAnswer(null)
    setLeft([])
    setProblem(null)
    try {
      const d = await call('/api/lab/strategies', text ? { idea: text } : undefined)
      if (d.status === 401) setAnswer({ is: 'needs_account', idea: text })
      else if (!d.ok) setProblem({ text: d.error, upgrade: d.status === 402 })
      else if (d.strategies.length) setAnswer({ is: 'strategies', idea: text, note: d.note ?? '', strategies: d.strategies })
      else setAnswer({ is: 'impossible', reason: d.reason, suggestion: d.suggestion })
    } catch {
      setProblem({ text: 'We got no answer. Check your connection and try again.' })
    }
    setBusy(null)
    if (text) refresh()
  }

  async function run(from: string, chosen: Strategy[]) {
    setBusy('run')
    setProblem(null)
    try {
      const d = await call('/api/agents', {
        idea: from,
        agents: chosen.map(({ name, why, spec }) => ({ name, why, spec })),
      })
      if (d.status === 401) {
        window.location.href = signUp(from)
        return
      }
      if (d.ok) setAnswer({ is: 'running', agents: d.agents })
      else setProblem({ text: d.error, upgrade: d.status === 402 })
    } catch {
      setProblem({ text: 'We got no answer. Press it again: an agent that already started is not made twice.' })
    }
    setBusy(null)
  }

  // Read once and taken out of the address, so a reload does not spend another idea:
  //   ?idea=   kept through sign-up: go
  //   ?money=  the same, for ours
  //   ?draft=  "Build a variation" of an agent: to edit first
  useEffect(() => {
    if (opened.current) return
    opened.current = true
    const url = new URL(window.location.href)
    const get = (k: string) => (url.searchParams.get(k) ?? '').trim().slice(0, MAX_IDEA)
    const said = get('idea')
    const ours = Boolean(get('money'))
    if (!said && !ours && !get('draft')) return
    window.history.replaceState(null, '', url.pathname)
    setIdea(said || get('draft'))
    if (said || ours) ask(said)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function submit(e?: FormEvent) {
    e?.preventDefault()
    if (idea.trim()) ask(idea.trim())
  }

  const trouble = problem && (
    <p className="cr-warn" role="alert">
      {problem.text} {problem.upgrade && <Link href="/pricing">See Pro</Link>}
    </p>
  )

  return (
    <div className="cr-page">
      <h1 className="cr-h1" id="cr-ask">What&apos;s your betting idea?</h1>
      <p className="cr-sub">
        Say what you believe, in your own words. We turn it into up to five agents that bet on it, and you choose
        which ones run.
      </p>

      <form className="cr-idea" onSubmit={submit}>
        <textarea
          className="cr-idea-box"
          aria-labelledby="cr-ask"
          placeholder="e.g. Barcelona are very strong this year, they will win everything"
          value={idea}
          maxLength={MAX_IDEA}
          rows={3}
          onChange={(e) => setIdea(e.target.value)}
          onKeyDown={(e) => {
            // Enter sends, Shift+Enter is a new line — the habit of every chat box.
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              submit()
            }
          }}
          disabled={busy !== null}
        />
        <div className="cr-idea-foot">
          <span className="cr-count">
            {me && !me.user
              ? `Free account, ${FREE_DAILY_LIMIT.lab} ideas a day`
              : me?.lab?.limit != null && `${me.lab.remaining} of ${me.lab.limit} free ideas left today`}
          </span>
          <button type="submit" className="tp-go cr-go" disabled={busy !== null || !idea.trim()}>
            {busy === 'idea' ? 'Writing…' : 'Create my agents'}
          </button>
        </div>
      </form>

      <div className="cr-answer" ref={answerRef} aria-live="polite">
        {busy === 'idea' && (
          <p className="cr-wait">
            <span className="scan-spinner" /> Writing your strategies and testing them on past games. It can take half a
            minute.
          </p>
        )}

        {answer?.is === 'strategies' && (
          <Choose
            answer={answer}
            left={left}
            onToggle={(i) => setLeft(left.includes(i) ? left.filter((x) => x !== i) : [...left, i])}
            busy={busy !== null}
            onRun={(chosen) => run(answer.idea, chosen)}
          >
            {trouble}
          </Choose>
        )}

        {answer?.is === 'impossible' && (
          <>
            <h2 className="cr-h2">No agent can bet on that yet</h2>
            <p className="cr-lead">{answer.reason}</p>
            {answer.suggestion && (
              <button
                type="button"
                className="np-btn np-btn-primary"
                onClick={() => {
                  setIdea(answer.suggestion)
                  ask(answer.suggestion)
                }}
              >
                Try “{answer.suggestion}”
              </button>
            )}
          </>
        )}

        {answer?.is === 'needs_account' && (
          <>
            <h2 className="cr-h2">Your idea needs a free account</h2>
            <p className="cr-lead">
              {FREE_DAILY_LIMIT.lab} ideas a day, no card. What you wrote is kept, and we start on it when you are back.
            </p>
            <Link className="np-btn np-btn-primary" href={signUp(answer.idea)}>
              Create a free account
            </Link>
          </>
        )}

        {answer?.is === 'running' && <Running agents={answer.agents} />}

        {answer?.is !== 'strategies' && trouble}
      </div>

      {!answer && busy !== 'idea' && (
        <div className="cr-ours">
          <p>No idea?</p>
          <button type="button" className="np-btn" disabled={busy !== null} onClick={() => ask('')}>
            {busy === 'ours' ? 'Getting them…' : 'Just make me money'}
          </button>
          <p className="cr-fine">
            You get strategies of ours, and they may not make money. Ideas that come from people and are tested can do
            better.
          </p>
        </div>
      )}

      <p className="cr-fine cr-paper">Agents place practice bets at real Polymarket prices. No real money.</p>
    </div>
  )
}

/** The strategies, all chosen until someone leaves one out, and the button that runs them. */
function Choose({
  answer,
  left,
  onToggle,
  busy,
  onRun,
  children,
}: {
  answer: Extract<Answer, { is: 'strategies' }>
  /** The ones left out, by position. */
  left: number[]
  onToggle: (i: number) => void
  busy: boolean
  onRun: (chosen: Strategy[]) => void
  /** Why it did not run, beside the button that was pressed. */
  children: React.ReactNode
}) {
  const { idea, note, strategies } = answer
  const chosen = strategies.filter((_, i) => !left.includes(i))
  return (
    <>
      <h2 className="cr-h2">{idea ? `${agents(strategies.length)} from your idea` : `Our ${agents(strategies.length)}`}</h2>
      <p className="cr-lead">
        {idea
          ? note
          : 'We picked these because they did best on past games, so expect less from here on. They may not make money.'}{' '}
        Each one runs on its own and places one practice bet of 1 unit per game. Untick any you don&apos;t want.
      </p>

      <ol className="cr-cards">
        {strategies.map((s, i) => (
          <li key={i} className={`cr-card${left.includes(i) ? ' is-out' : ''}`}>
            <label className="cr-pick">
              <input type="checkbox" checked={!left.includes(i)} disabled={busy} onChange={() => onToggle(i)} />
              <b>{s.name}</b>
              <span>{s.why}</span>
            </label>
            <StrategyRows spec={s.spec}>
              <Row k="Past">
                <PastSays past={s.past} leagues={s.spec.leagues} />
              </Row>
            </StrategyRows>
          </li>
        ))}
      </ol>

      <div className="cr-run">
        {children}
        <button type="button" className="tp-go" disabled={busy || !chosen.length} onClick={() => onRun(chosen)}>
          {busy ? 'Starting…' : chosen.length ? `Run ${agents(chosen.length)}` : 'Choose an agent'}
        </button>
      </div>
    </>
  )
}

function Running({ agents: made }: { agents: NewAgent[] }) {
  const on = made.filter((a) => a.running).length
  return (
    <>
      <h2 className="cr-h2">{on === 1 ? '1 agent is' : `${on} agents are`} running</h2>
      <p className="cr-lead">Each one bets on the next games that fit its rule. Come back to see how it does.</p>
      <ul className="cr-made">
        {made.map((a) => (
          <li key={a.id}>
            <Link href={`/agent/${a.id}`}>{a.name}</Link>
            {a.had && (a.running ? ' · you already had it' : ' · you already had it, not running')}
          </li>
        ))}
      </ul>
      <Link className="np-btn np-btn-primary" href="/agent">
        My agents
      </Link>
    </>
  )
}
