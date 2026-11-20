import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import { documentQuery } from '../api/queries'
import PageViewer from '../components/PageViewer'
import QueryState from '../components/QueryState'
import StatusBadge from '../components/StatusBadge'
import { isProcessing } from '../documents'

export default function DocumentPage() {
  const { documentId = '' } = useParams()
  const query = useQuery(documentQuery(documentId))
  return (
    <QueryState query={query} label="the document">
      {(doc) => (
        <>
          <p>
            <Link to="/">← Queue</Link>
          </p>
          <h1>{doc.filename}</h1>
          <p>
            <StatusBadge status={doc.status} />{' '}
            <span className="muted">{doc.final_fields.length} fields</span>
          </p>
          {doc.pages.length > 0 ? (
            <PageViewer pages={doc.pages} fields={doc.final_fields} />
          ) : (
            <p className="muted">
              {isProcessing(doc) ? 'Rendering pages…' : 'No page images for this document.'}
            </p>
          )}
        </>
      )}
    </QueryState>
  )
}
