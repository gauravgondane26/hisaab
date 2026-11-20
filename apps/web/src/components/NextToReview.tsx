import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { documentsQuery } from '../api/queries'

type Props = {
  /** The document on screen, skipped. */
  currentId?: string
  /** Wording of the link, e.g. "Start reviewing". */
  label?: string
}

/**
 * A link to the next document needing review. The API already sorts the list review-first,
 * lowest confidence first, so "next" is the first such document that isn't on screen.
 */
export default function NextToReview({ currentId, label = 'Next to review' }: Props) {
  const query = useQuery(documentsQuery())
  if (!query.data) return null
  const next = query.data.find((d) => d.status === 'needs_review' && d.id !== currentId)
  if (!next) {
    return <span className="muted">No {currentId ? 'other ' : ''}documents need review.</span>
  }
  return (
    <Link className="button-primary" to={`/documents/${next.id}`}>
      {label}: {next.filename} →
    </Link>
  )
}
