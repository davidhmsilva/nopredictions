/** The signed-in user's agents: list them, or start new ones from the strategies
 *  they chose on Create.
 *
 *  Signed out is a 401 here, unlike /api/me — there is nothing to show someone
 *  who has no agents, and the page turns the 401 into a sign-in prompt.
 */

import { NextResponse } from 'next/server'
import { currentUser } from '../../lib/supabaseAuth'
import { listAgents, startAgents } from '../../lib/agents'
import { MAX_STRATEGIES } from '../../lib/strategyPrompt'

export const dynamic = 'force-dynamic'
export const maxDuration = 60

const SIGNED_OUT = { ok: false, error: 'Sign in to see your agents.' }

export async function GET() {
  const user = await currentUser()
  if (!user) return NextResponse.json(SIGNED_OUT, { status: 401 })
  try {
    return NextResponse.json({ ok: true, ...(await listAgents(user.id)) })
  } catch (err) {
    console.error('/api/agents GET failed', err)
    return NextResponse.json({ ok: false, error: 'Could not load your agents.' }, { status: 502 })
  }
}

export async function POST(request: Request) {
  const user = await currentUser()
  if (!user) return NextResponse.json(SIGNED_OUT, { status: 401 })

  let body: { idea?: unknown; agents?: unknown }
  try {
    body = await request.json()
  } catch {
    return NextResponse.json({ ok: false, error: 'Invalid request body.' }, { status: 400 })
  }
  const idea = String(body.idea ?? '').trim()
  const chosen = Array.isArray(body.agents) ? body.agents : []
  if (idea.length > 500 || !chosen.length || chosen.length > MAX_STRATEGIES) {
    return NextResponse.json({ ok: false, error: `Choose 1 to ${MAX_STRATEGIES} agents to run.` }, { status: 400 })
  }

  try {
    const r = await startAgents(
      user.id,
      idea,
      chosen.map((c) => ({ name: String(c?.name ?? ''), why: String(c?.why ?? ''), spec: c?.spec })),
    )
    return NextResponse.json(r, { status: r.ok ? 201 : r.status })
  } catch (err) {
    console.error('/api/agents POST failed', err)
    return NextResponse.json({ ok: false, error: 'Could not start your agents. Try again.' }, { status: 502 })
  }
}
