import type { components } from './api/schema'
import { FIELD_ORDER } from './fields'

type Ratio = components['schemas']['Ratio']

/** Every scored check in invoice reading order (line items are scored as count and sum). */
export const CHECK_ORDER: readonly string[] = [
  ...FIELD_ORDER.filter((f) => f !== 'line_items'),
  'line_item_count',
  'line_items_sum',
]

/**
 * Accuracy bins for the heatmap, darkest = most accurate, on the sequential blue ramp
 * (dataviz reference palette steps 100/250/400/550/700). Bins, not a continuous scale: most
 * fields sit between 90% and 100%, where a linear 0–100 scale would paint them all one shade.
 */
export const ACCURACY_BINS = [
  { min: 100, label: '100%' },
  { min: 95, label: '95–99%' },
  { min: 80, label: '80–94%' },
  { min: 50, label: '50–79%' },
  { min: 0, label: 'Below 50%' },
] as const

export function percent({ hits, total }: Ratio): number | null {
  return total === 0 ? null : (hits / total) * 100
}

/** Index into ACCURACY_BINS, or null for an empty ratio. */
export function accuracyBin(ratio: Ratio): number | null {
  const p = percent(ratio)
  if (p === null) return null
  return ACCURACY_BINS.findIndex((bin) => p >= bin.min)
}

export function formatPercent(ratio: Ratio): string {
  const p = percent(ratio)
  if (p === null) return '—'
  return p === 100 ? '100%' : `${p.toFixed(1)}%`
}

export type DatasetGroup = 'synthetic' | 'public' | 'reviewed'

/** Synthetic sets are generated here; public ones are third-party or real invoices
 * (`external/`, `private/`); `corrections` scores the uploads a reviewer corrected. */
export function datasetGroup(dataset: string): DatasetGroup {
  if (dataset === 'corrections') return 'reviewed'
  if (dataset.startsWith('synthetic')) return 'synthetic'
  return 'public'
}

export const GROUP_LABELS: Record<DatasetGroup, string> = {
  synthetic: 'Synthetic',
  public: 'Public and real',
  reviewed: 'Reviewed uploads',
}
