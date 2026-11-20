// Document statuses come from DOCUMENT_STATUSES in apps/api/src/hisaab_api/models.py.
const TONES: Record<string, string> = {
  needs_review: 'warning',
  done: 'positive',
  failed: 'error',
}

export default function StatusBadge({ status }: { status: string }) {
  return <span className={`badge badge-${TONES[status] ?? 'neutral'}`}>{status.replace(/_/g, ' ')}</span>
}
