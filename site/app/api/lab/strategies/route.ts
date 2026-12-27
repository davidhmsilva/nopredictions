/** One idea → the strategies agents could run on it (POST). For someone with no idea,
 *  the ones we offer (GET). Nothing is saved here: that is POST /api/agents. */

import { NextResponse } from 'next/server'
import { readFailureMessage } from '../../../lib/claudeJson'
import { noteIdea } from '../../../lib/ideaLog'
import { isInplaySpec } from '../../../lib/inplaySpec'
import { claimUse, refundUse, refusalMessage } from '../../../lib/plan'
import { ourStrategies, withPast, writeStrategies, type Written } from '../../../lib/strategies'
import { currentUser } from '../../../lib/supabaseAuth'

export const dynamic = 'force-dynamic'
export const maxDuration = 60

const MAX_IDEA = 500

// Pro has no daily limit, so this is what stops a script.
const hits = new Map<string, number[]>()
function rateLimited(key: string): boolean {
  const now = Date.now()
  const arr = (hits.get(key) ?? []).filter((t) => now - t < 60_000)
  arr.push(now)
  hits.set(key, arr)
  return arr.length > 10
}

/** Ours: no account and no model call, and the same for everybody. */
export async function GET() {
  const strategies = await ourStrategies()
  // An answer that is missing its numbers must not be kept for the next visitors.
  const whole = strategies.every((s) => s.past)
  return NextResponse.json(
    { ok: true, strategies },
    { headers: { 'Cache-Control': whole ? 'public, s-maxage=3600, stale-while-revalidate=86400' : 'no-store' } },
  )
}

export async function POST(request: Request) {
  let idea: string
  try {
    idea = String((await request.json())?.idea ?? '').trim()
  } catch {
    return NextResponse.json({ ok: false, error: 'Invalid request body.' }, { status: 400 })
  }
  if (!idea || idea.length > MAX_IDEA) {
    return NextResponse.json({ ok: false, error: `An idea is 1 to ${MAX_IDEA} characters.` }, { status: 400 })
  }

  // The gate sits after the checks that cost nothing and before the model call that
  // costs money.
  const user = await currentUser()
  if (user && rateLimited(user.id)) {
    return NextResponse.json({ ok: false, error: 'Too many ideas in a minute. Slow down.' }, { status: 429 })
  }
  const use = await claimUse(user?.id ?? null, 'lab')
  if (!user || !use.allowed) {
    return NextResponse.json({ ok: false, error: refusalMessage(use) }, { status: user ? 402 : 401 })
  }

  let written: Written
  try {
    written = await writeStrategies(idea)
  } catch (err) {
    console.error('/api/lab/strategies failed', err)
    await refundUse(user.id, 'lab')
    return NextResponse.json({ ok: false, error: readFailureMessage(err) }, { status: 502 })
  }

  if (!written.possible) {
    const { reason, suggestion } = written
    await noteIdea({ idea, kind: 'prematch', supported: false, reason, suggestion })
    return NextResponse.json({ ok: true, strategies: [], reason, suggestion })
  }
  await noteIdea({
    idea,
    kind: isInplaySpec(written.strategies[0].spec) ? 'inplay' : 'prematch',
    supported: true,
    spec: written.strategies.map(({ name, spec }) => ({ name, spec })),
  })
  return NextResponse.json({ ok: true, note: written.note, strategies: await withPast(written.strategies) })
}
