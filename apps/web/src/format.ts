import type { components } from './api/schema'

const dateTime = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' })

export function formatDateTime(iso: string): string {
  return dateTime.format(new Date(iso))
}

/** A Decimal-string confidence as "0.45"; none shows a dash. */
export function formatConfidence(confidence: string | null): string {
  return confidence === null ? '—' : Number(confidence).toFixed(2)
}

/** "97.5% (39/40)"; an empty ratio shows a dash, not 0%. */
export function formatRatio({ hits, total }: components['schemas']['Ratio']): string {
  if (total === 0) return '—'
  return `${((hits / total) * 100).toFixed(1)}% (${hits}/${total})`
}
