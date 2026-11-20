import type { components } from './api/schema'

export type DocumentListItem = components['schemas']['DocumentListItem']

// Statuses with a job still running (DOCUMENT_STATUSES in apps/api/src/hisaab_api/models.py).
export const PROCESSING = new Set(['uploaded', 'ocr_done', 'extracted'])

export function isProcessing(doc: { status: string }): boolean {
  return PROCESSING.has(doc.status)
}

export type StatusTotals = { review: number; processing: number; done: number; failed: number }

export function statusTotals(documents: DocumentListItem[]): StatusTotals {
  const totals: StatusTotals = { review: 0, processing: 0, done: 0, failed: 0 }
  for (const doc of documents) {
    if (doc.status === 'needs_review') totals.review++
    else if (isProcessing(doc)) totals.processing++
    else if (doc.status === 'failed') totals.failed++
    else totals.done++
  }
  return totals
}
