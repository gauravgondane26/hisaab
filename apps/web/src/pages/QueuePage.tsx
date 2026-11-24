import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { documentsQuery } from '../api/queries'
import QueryState from '../components/QueryState'
import RetryButton from '../components/RetryButton'
import StatusBadge from '../components/StatusBadge'
import NextToReview from '../components/NextToReview'
import UploadZone from '../components/UploadZone'
import { failureTitle, statusTotals, type DocumentListItem } from '../documents'
import { formatConfidence, formatDateTime } from '../format'

export default function QueuePage() {
  const query = useQuery(documentsQuery())
  return (
    <>
      <h1>Documents</h1>
      <UploadZone />
      <QueryState query={query} label="documents">
        {(documents) =>
          documents.length === 0 ? (
            <p className="muted">No documents yet. Upload an invoice to start.</p>
          ) : (
            <>
              <div className="queue-summary">
                <Totals documents={documents} />
                <NextToReview label="Start reviewing" />
              </div>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">File</th>
                      <th scope="col">Status</th>
                      <th scope="col" className="num">To review</th>
                      <th scope="col" className="num">Lowest confidence</th>
                      <th scope="col">Uploaded</th>
                    </tr>
                  </thead>
                  <tbody>
                    {documents.map((doc) => (
                      <tr key={doc.id}>
                        <td>
                          <Link to={`/documents/${doc.id}`} translate="no">
                            {doc.filename}
                          </Link>
                        </td>
                        <td>
                          <StatusBadge status={doc.status} />
                          {doc.status === 'failed' ? (
                            <span className="status-note">
                              <span title={doc.failure_reason ?? undefined}>{failureTitle(doc)}</span>
                              <RetryButton documentId={doc.id} filename={doc.filename} className="button-link" />
                            </span>
                          ) : null}
                        </td>
                        <td className="num">
                          {doc.field_count === 0 ? '—' : `${doc.review_count} of ${doc.field_count}`}
                        </td>
                        <td className="num">{formatConfidence(doc.min_confidence)}</td>
                        <td className="date">{formatDateTime(doc.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )
        }
      </QueryState>
    </>
  )
}

function Totals({ documents }: { documents: DocumentListItem[] }) {
  const totals = statusTotals(documents)
  const parts = [
    `${totals.review} need review`,
    `${totals.processing} processing`,
    `${totals.done} done`,
    ...(totals.failed > 0 ? [`${totals.failed} failed`] : []),
  ]
  return <p className="muted">{parts.join(' · ')}</p>
}
