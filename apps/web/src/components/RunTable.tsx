import { formatPercent } from '../accuracy'
import type { components } from '../api/schema'
import { type DashboardRun, isDirty, wrongUnflagged } from '../dashboard'
import { formatDateTime } from '../format'

type Ratio = components['schemas']['Ratio']

/** The compared runs, one row each: the numbers that decide between configs. Counts and the
 * run's start time are in each cell's title so the table stays short. */
export default function RunTable({ runs }: { runs: DashboardRun[] }) {
  if (runs.length === 0) return <p className="muted">No runs selected.</p>
  return (
    <div className="table-wrap">
      <table className="table run-table">
        <caption className="visually-hidden">Runs</caption>
        <thead>
          <tr>
            <th scope="col">Config</th>
            <th scope="col" className="num" title="Share of fields read correctly">
              Field acc.
            </th>
            <th scope="col" className="num" title="Share of documents with every field correct">
              Doc acc.
            </th>
            <th scope="col" className="num">
              $/doc
            </th>
            <th scope="col" className="num" title="Documents sent to human review">
              To review
            </th>
            <th scope="col" className="num" title="Wrong values nobody was told to look at">
              Unflagged
            </th>
            <th scope="col" className="num">
              Run
            </th>
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <tr key={run.id}>
              <th scope="row" className="mono" translate="no">
                {run.config_name}
              </th>
              <Pct ratio={run.scalar_accuracy} />
              <Pct ratio={run.document_accuracy} />
              <td className="num">${run.cost_per_document_usd}</td>
              {run.routing ? (
                <Pct ratio={run.routing.review_documents} />
              ) : (
                <td className="num muted" title="Single tier: nothing is sent to review">
                  —
                </td>
              )}
              <td className="num">{wrongUnflagged(run)}</td>
              <td className="num" title={`Started ${formatDateTime(run.created_at)}, ${run.git_sha}`}>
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
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Pct({ ratio }: { ratio: Ratio }) {
  return (
    <td className="num" title={`${ratio.hits} of ${ratio.total}`}>
      {formatPercent(ratio)}
    </td>
  )
}
