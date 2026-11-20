import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import { documentQuery } from '../api/queries'
import type { components } from '../api/schema'
import FieldPanel from '../components/FieldPanel'
import { useFieldFocus } from '../components/fieldFocus'
import PageViewer from '../components/PageViewer'
import QueryState from '../components/QueryState'
import StatusBadge from '../components/StatusBadge'
import { isProcessing } from '../documents'

type Detail = components['schemas']['DocumentDetail']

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
            <StatusBadge status={doc.status} />
          </p>
          <Review key={doc.id} doc={doc} />
        </>
      )}
    </QueryState>
  )
}

function Review({ doc }: { doc: Detail }) {
  const focus = useFieldFocus()
  return (
    <div className="document-layout">
      {doc.pages.length > 0 ? (
        <PageViewer pages={doc.pages} fields={doc.final_fields} focus={focus} />
      ) : (
        <p className="muted">
          {isProcessing(doc) ? 'Rendering pages…' : 'No page images for this document.'}
        </p>
      )}
      {doc.final_fields.length > 0 ? (
        <FieldPanel documentId={doc.id} fields={doc.final_fields} focus={focus} />
      ) : (
        <p className="muted">{isProcessing(doc) ? 'Extracting fields…' : 'No fields extracted.'}</p>
      )}
    </div>
  )
}
