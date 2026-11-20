import { useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router'
import { documentQuery } from '../api/queries'
import QueryState from '../components/QueryState'
import StatusBadge from '../components/StatusBadge'

export default function DocumentPage() {
  const { documentId = '' } = useParams()
  const query = useQuery(documentQuery(documentId))
  return (
    <QueryState query={query} label="the document">
      {(doc) => (
        <>
          <h1>{doc.filename}</h1>
          <p>
            <StatusBadge status={doc.status} />{' '}
            <span className="muted">{doc.final_fields.length} fields</span>
          </p>
        </>
      )}
    </QueryState>
  )
}
