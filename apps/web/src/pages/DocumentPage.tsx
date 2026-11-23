import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import { documentQuery } from '../api/queries'
import type { components } from '../api/schema'
import FieldPanel from '../components/FieldPanel'
import { useFieldFocus } from '../components/fieldFocus'
import NextToReview from '../components/NextToReview'
import PageViewer from '../components/PageViewer'
import QueryState from '../components/QueryState'
import StatusBadge from '../components/StatusBadge'
import { isProcessing } from '../documents'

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
    return (
      <p role="alert" className="state-banner state-banner-error">
        Processing failed for this document. Upload it again to retry.
      </p>
    )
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
