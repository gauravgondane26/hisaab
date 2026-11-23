import type { components } from '../api/schema'
import { formatPercent, percent } from '../accuracy'
import { type DashboardRun, wrongUnflagged } from '../dashboard'

type Ratio = components['schemas']['Ratio']

const COLUMNS = [
  { key: 'escalated_fields', label: 'Fields escalated' },
  { key: 'escalated_documents', label: 'Documents escalated' },
  { key: 'review_fields', label: 'Fields to review' },
  { key: 'review_documents', label: 'Documents to review' },
] as const

/**
 * How often each config spends the strong tier and a human's time, beside what slips past
 * both. Rates are bars inside their cells (one measure per column, 0–100%), values printed.
 */
export default function RoutingRates({ runs }: { runs: DashboardRun[] }) {
  if (runs.length === 0) return <p className="muted">No runs to show.</p>
  return (
    <div className="table-wrap">
      <table className="table rates">
        <caption className="visually-hidden">Escalation and review rates per config</caption>
        <thead>
          <tr>
            <th scope="col">Config</th>
            {COLUMNS.map((c) => (
              <th key={c.key} scope="col">
                {c.label}
              </th>
            ))}
            <th scope="col" className="num">
              Wrong, not flagged
            </th>
          </tr>
        </thead>
        <tbody>
          {runs.map((run) => (
            <tr key={run.config_name}>
              <th scope="row" className="mono" translate="no">
                {run.config_name}
              </th>
              {COLUMNS.map((c) =>
                run.routing ? (
                  <td key={c.key}>
                    <RateBar ratio={run.routing[c.key]} />
                  </td>
                ) : (
                  <td key={c.key} className="muted" title="Single tier: nothing is escalated or flagged">
                    —
                  </td>
                ),
              )}
              <td className="num">{wrongUnflagged(run)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function RateBar({ ratio }: { ratio: Ratio }) {
  const p = percent(ratio) ?? 0
  return (
    <div className="rate" title={`${ratio.hits} of ${ratio.total}`}>
      <span className="rate-track" aria-hidden="true">
        <span className="rate-fill" style={{ width: `${p}%` }} />
      </span>
      <span className="rate-value">
        {formatPercent(ratio)} <span className="muted">({ratio.hits}/{ratio.total})</span>
      </span>
    </div>
  )
}
