import { type DashboardRun, isDirty } from '../dashboard'
import { formatDateTime, formatRatio } from '../format'

type Props = {
  runs: DashboardRun[]
  hidden: Set<string>
  onToggle: (config: string) => void
}

/** The runs being compared, one per config; unchecking one leaves it out of the comparison. */
export default function RunPicker({ runs, hidden, onToggle }: Props) {
  const shown = runs.filter((run) => !hidden.has(run.config_name)).length
  return (
    <section aria-labelledby="runs-title">
      <div className="section-head">
        <h2 id="runs-title">Runs</h2>
        <p className="muted" role="status">
          Comparing {shown} of {runs.length}
        </p>
      </div>
      <div className="table-wrap">
        <table className="table" aria-labelledby="runs-title">
          <thead>
            <tr>
              <th scope="col">
                <span className="visually-hidden">Include</span>
              </th>
              <th scope="col">Config</th>
              <th scope="col" className="num">
                Run
              </th>
              <th scope="col">Started</th>
              <th scope="col" className="num">
                Field accuracy
              </th>
              <th scope="col" className="num">
                Document accuracy
              </th>
              <th scope="col" className="num">
                $/doc
              </th>
              <th scope="col" className="num">
                Documents to review
              </th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => {
              const included = !hidden.has(run.config_name)
              const id = `include-${run.config_name}`
              return (
                <tr key={run.id} className={included ? undefined : 'row-excluded'}>
                  <td>
                    <input
                      id={id}
                      type="checkbox"
                      checked={included}
                      onChange={() => onToggle(run.config_name)}
                    />
                  </td>
                  <th scope="row" className="mono" translate="no">
                    <label htmlFor={id}>{run.config_name}</label>
                  </th>
                  <td className="num">
                    {isDirty(run) && (
                      <span
                        className="badge badge-warning run-dirty"
                        title="Recorded from a working tree with uncommitted changes; see docs/results.md"
                      >
                        dirty
                      </span>
                    )}
                    {run.id}
                  </td>
                  <td className="date">{formatDateTime(run.created_at)}</td>
                  <td className="num">{formatRatio(run.scalar_accuracy)}</td>
                  <td className="num">{formatRatio(run.document_accuracy)}</td>
                  <td className="num">${run.cost_per_document_usd}</td>
                  <td className="num">
                    {run.routing ? formatRatio(run.routing.review_documents) : '—'}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}
