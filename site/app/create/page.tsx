import type { Metadata } from 'next'
import { AppShell } from '../components/AppShell'
import { Builder } from './Builder'

export const metadata: Metadata = {
  title: 'Create AI betting agents from your idea — NOPREDICTIONS',
  description:
    'Say what you believe in your own words. We turn it into up to five agents that bet on it, show how they would have done on 14 years of real odds, and you choose which ones paper-trade every game that fits.',
  alternates: { canonical: '/create' },
}

export default function CreatePage() {
  return (
    <AppShell>
      <Builder />
    </AppShell>
  )
}
