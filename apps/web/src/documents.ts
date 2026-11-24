import type { components } from './api/schema'

export type DocumentListItem = components['schemas']['DocumentListItem']

// Statuses with a job still running (DOCUMENT_STATUSES in apps/api/src/hisaab_api/models.py).
const PROCESSING = new Set(['uploaded', 'ocr_done', 'extracted'])

export function isProcessing(doc: { status: string }): boolean {
  return PROCESSING.has(doc.status)
}

type FailedStep = NonNullable<DocumentListItem['failed_step']>

// The worker step a failed document stopped at (PIPELINE_STEPS in apps/api/.../models.py).
export const STEP_LABELS: Record<FailedStep, string> = {
  ocr: 'OCR',
  extract: 'Extraction',
  cascade: 'Escalation',
}

/** "Extraction failed"; a failure without a step (none are written that way) says so plainly. */
export function failureTitle(doc: { failed_step?: FailedStep | null }): string {
  return `${doc.failed_step ? STEP_LABELS[doc.failed_step] : 'Processing'} failed`
}

/** Shown beside a disabled retry while the daily spend cap holds model calls back. */
export const CAPPED_HINT = 'Model calls are paused until the daily spend cap resets.'

type StatusTotals = { review: number; processing: number; done: number; failed: number }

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
