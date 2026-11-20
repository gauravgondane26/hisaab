import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { documentsQuery } from '../api/queries'
import QueryState from '../components/QueryState'
import StatusBadge from '../components/StatusBadge'
import { formatDateTime } from '../format'

export default function QueuePage() {
  const query = useQuery(documentsQuery())
  return (
    <>
      <h1>Documents</h1>
      <QueryState query={query} label="documents">
        {(documents) =>
          documents.length === 0 ? (
            <p className="muted">No documents yet.</p>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">File</th>
                    <th scope="col">Status</th>
                    <th scope="col">Uploaded</th>
                  </tr>
                </thead>
                <tbody>
                  {documents.map((doc) => (
                    <tr key={doc.id}>
                      <td>
                        <Link to={`/documents/${doc.id}`}>{doc.filename}</Link>
                      </td>
                      <td>
                        <StatusBadge status={doc.status} />
                      </td>
                      <td className="date">{formatDateTime(doc.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        }
      </QueryState>
    </>
  )
}
