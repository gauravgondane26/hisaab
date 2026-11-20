import { useQuery } from '@tanstack/react-query'
import { evalRunsQuery } from '../api/queries'
import QueryState from '../components/QueryState'
import { formatDateTime, formatRatio } from '../format'

export default function EvalRunsPage() {
  const query = useQuery(evalRunsQuery())
  return (
    <>
      <h1>Eval runs</h1>
      <QueryState query={query} label="eval runs">
        {(runs) =>
          runs.length === 0 ? (
            <p className="muted">No eval runs yet.</p>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col" className="num">Run</th>
                    <th scope="col">Config</th>
                    <th scope="col">Dataset</th>
                    <th scope="col" className="num">Field accuracy</th>
                    <th scope="col" className="num">$/doc</th>
                    <th scope="col">Started</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((run) => (
                    <tr key={run.id}>
                      <td className="num">{run.id}</td>
                      <td className="mono" translate="no">
                        {run.config_name}
                      </td>
                      <td className="mono" translate="no">
                        {run.dataset}
                      </td>
                      <td className="num">{formatRatio(run.scalar_accuracy)}</td>
                      <td className="num">{run.cost_per_document_usd}</td>
                      <td className="date">{formatDateTime(run.created_at)}</td>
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
