/** Ask Claude for one JSON object. Server only.
 *
 *  The JSON is asked for in the prompt and checked by the caller. Structured outputs
 *  need Anthropic's grammar compiler, which on 2026-09-29 answered every request with
 *  503 after ~19s while plain requests answered in ~3s. A reply that cannot be read is
 *  asked for once more. Everything together gets BUDGET_MS, so a route always has
 *  time left to answer inside Vercel's 60s.
 */
import Anthropic from '@anthropic-ai/sdk'

const MODEL = 'claude-opus-5-5'
// Opus 5.5 can decline; the fallback re-runs the same request on Opus 4.8
// inside the same call rather than leaving Create with nothing to show.
const FALLBACK = [{ model: 'claude-opus-4-8' }]

const BUDGET_MS = 40_000

export class ClaudeDeclined extends Error {}

/** Why reading an idea failed, in the user's terms. Rephrasing can only help
 *  when the model read the words and could not use them. When the API itself
 *  refused (no credit, an outage, a timeout), telling someone to change their
 *  idea sends them chasing a fault that is ours. */
export function readFailureMessage(err: unknown): string {
  return err instanceof Anthropic.APIError || (err as Error)?.message === 'ANTHROPIC_API_KEY not set'
    ? 'The AI that reads ideas is unavailable right now. Nothing was spent — try again in a few minutes.'
    : 'We could not turn that into a strategy. Try saying it a different way.'
}

function firstObject(text: string): unknown {
  const a = text.indexOf('{')
  const b = text.lastIndexOf('}')
  if (a < 0 || b <= a) return null
  try {
    return JSON.parse(text.slice(a, b + 1))
  } catch {
    return null
  }
}

/** `read` turns the reply into what the caller needs, or null when it cannot. */
export async function askJson<T>(system: string, user: string, read: (reply: unknown) => T | null): Promise<T> {
  if (!process.env.ANTHROPIC_API_KEY) throw new Error('ANTHROPIC_API_KEY not set')
  const client = new Anthropic({ maxRetries: 1 })
  const signal = AbortSignal.timeout(BUDGET_MS)
  for (let attempt = 0; attempt < 2; attempt++) {
    const msg = await client.beta.messages.create(
      {
        model: MODEL,
        max_tokens: 8000,
        betas: ['server-side-fallback-2026-06-01'],
        fallbacks: FALLBACK,
        output_config: { effort: 'low' },
        // The same few thousand words every time: people try more than one idea.
        system: [{ type: 'text', text: system, cache_control: { type: 'ephemeral' } }],
        messages: [{ role: 'user', content: user }],
      },
      { signal },
    )
    if (msg.stop_reason === 'refusal') throw new ClaudeDeclined('declined')
    const text = msg.content.map((c) => (c.type === 'text' ? c.text : '')).join('')
    const answer = read(firstObject(text))
    if (answer != null) return answer
    console.error('unreadable reply', msg.stop_reason, text.slice(0, 500))
  }
  throw new Error('unreadable reply')
}
