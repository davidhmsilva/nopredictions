import type { Metadata } from 'next'
import { AppShell } from './components/AppShell'
import { Builder } from './create/Builder'

export const metadata: Metadata = { alternates: { canonical: '/' } }

/** Home is the product: say your idea, get agents. */
export default function HomePage() {
  return (
    <AppShell>
      <Builder />
    </AppShell>
  )
}
