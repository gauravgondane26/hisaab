import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import { documentQuery, spendQuery } from '../api/queries'
import type { components } from '../api/schema'
import FieldPanel from '../components/FieldPanel'
import { useFieldFocus } from '../components/fieldFocus'
import NextToReview from '../components/NextToReview'
import PageViewer from '../components/PageViewer'
import QueryState from '../components/QueryState'
import RetryButton from '../components/RetryButton'
import StatusBadge from '../components/StatusBadge'
import { CAPPED_HINT, failureTitle, isProcessing } from '../documents'

type Detail = components['schemas']['DocumentDetail']

const notFound = (
  <>
    <h1>Document not found</h1>
    <p className="muted">It may have been deleted, or the link is wrong.</p>
    <p>
      <Link to="/">Back to the queue</Link>
    </p>
  </>
)

export default function DocumentPage() {
  const { documentId = '' } = useParams()
  const query = useQuery(documentQuery(documentId))
  return (
    <QueryState query={query} label="the document" notFound={notFound}>
      {(doc) => (
        <>
          <p>
            <Link to="/">← Queue</Link>
          </p>
          <div className="doc-header">
            <div>
              <h1 translate="no">{doc.filename}</h1>
              <StatusBadge status={doc.status} />
            </div>
            <NextToReview currentId={doc.id} />
          </div>
          <Status doc={doc} />
          <Review key={doc.id} doc={doc} />
        </>
      )}
    </QueryState>
  )
}

/** One line on where the document stands, when there's something to say. */
function Status({ doc }: { doc: Detail }) {
  if (doc.status === 'failed') {
    return <Failure doc={doc} />
  }
  if (doc.status === 'done' && doc.final_fields.length > 0) {
    return (
      <p role="status" className="state-banner state-banner-done">
        All fields reviewed.
      </p>
    )
  }
  return null
}

/** Which step failed and why, with a retry that resumes there (finished steps are kept). */
function Failure({ doc }: { doc: Detail }) {
  const capped = useQuery(spendQuery()).data?.capped === true
  return (
    <div className="state-banner state-banner-error failure">
      <p role="alert">
        <strong>{failureTitle(doc)}.</strong>{' '}
        <span className="failure-reason">{doc.failure_reason ?? 'No reason was recorded.'}</span>
      </p>
      <div className="failure-actions">
        <RetryButton documentId={doc.id} filename={doc.filename} className="button-secondary" />
        <span className="failure-hint">
          {capped ? CAPPED_HINT : 'Retry runs it again from this step; finished steps are kept.'}
        </span>
      </div>
    </div>
  )
}

function Review({ doc }: { doc: Detail }) {
  const focus = useFieldFocus()
  const processing = isProcessing(doc)
  return (
    <div className="document-layout">
      {doc.pages.length > 0 ? (
        <PageViewer pages={doc.pages} fields={doc.final_fields} focus={focus} />
      ) : (
        <p className="muted">{processing ? 'Rendering pages…' : 'No page images for this document.'}</p>
      )}
      {doc.final_fields.length > 0 ? (
        <FieldPanel documentId={doc.id} fields={doc.final_fields} focus={focus} />
      ) : (
        <p className="muted">{processing ? 'Extracting fields…' : 'No fields extracted.'}</p>
      )}
    </div>
  )
}
