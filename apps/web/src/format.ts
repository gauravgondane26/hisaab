import type { components } from './api/schema'

const dateTime = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeStyle: 'short' })

export function formatDateTime(iso: string): string {
  return dateTime.format(new Date(iso))
}

/** "97.5% (39/40)"; an empty ratio shows a dash, not 0%. */
export function formatRatio({ hits, total }: components['schemas']['Ratio']): string {
  if (total === 0) return '—'
  return `${((hits / total) * 100).toFixed(1)}% (${hits}/${total})`
}
