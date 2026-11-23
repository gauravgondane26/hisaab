import { ACCURACY_BINS, accuracyBin, CHECK_ORDER, formatPercent } from '../accuracy'
import type { DashboardRun } from '../dashboard'
import { fieldLabel } from '../fields'

export type HeatmapColumn = {
  key: string
  header: string
  run: DashboardRun | undefined // undefined: no run there; the column shows dashes
}

export type HeatmapGroup = { label: string; span: number }

type Props = {
  caption: string
  columns: HeatmapColumn[]
  groups?: HeatmapGroup[] // header row above the columns, spans in column order
}

/**
 * Per-field accuracy as a table whose cells are tinted by accuracy bin. Every value is
 * printed, so the table is also the chart's table view; the hover title adds the counts and,
 * for cascades, what the router did with the field.
 */
export default function AccuracyHeatmap({ caption, columns, groups }: Props) {
  const checks = CHECK_ORDER.filter((check) =>
    columns.some((c) => c.run?.fields.some((f) => f.field_name === check)),
  )
  return (
    <div className="table-wrap">
      <table className="table heatmap">
        <caption className="visually-hidden">{caption}</caption>
        <thead>
          {groups && (
            <tr>
              <td />
              {groups.map((g) => (
                <th key={g.label} scope="colgroup" colSpan={g.span} className="heatmap-group">
                  {g.label}
                </th>
              ))}
            </tr>
          )}
          <tr>
            <th scope="col">Field</th>
            {columns.map((c) => (
              <th key={c.key} scope="col" className="num mono" translate="no">
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {checks.map((check) => (
            <tr key={check}>
              <th scope="row">{fieldLabel(check)}</th>
              {columns.map((c) => {
                const result = c.run?.fields.find((f) => f.field_name === check)
                if (!result) {
                  return (
                    <td key={c.key} className="num heat-empty">
                      —
                    </td>
                  )
                }
                const bin = accuracyBin(result.correct)
                const { hits, total } = result.correct
                const routed =
                  result.escalated === null || result.escalated === undefined
                    ? ''
                    : `; escalated ${result.escalated}, sent to review ${result.needs_review}, wrong and not flagged ${result.wrong_unflagged}`
                return (
                  <td
                    key={c.key}
                    className={`num heat-cell${bin === null ? '' : ` heat-${bin}`}`}
                    title={`${fieldLabel(check)}, ${c.header}: ${hits} of ${total} correct${routed}`}
                  >
                    {formatPercent(result.correct)}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** The bins' swatches, in the heatmap's order (most accurate first). */
export function AccuracyLegend() {
  return (
    <ul className="heat-legend" aria-label="Accuracy shading">
      {ACCURACY_BINS.map((bin, i) => (
        <li key={bin.label}>
          <span className={`heat-swatch heat-${i}`} aria-hidden="true" />
          {bin.label}
        </li>
      ))}
    </ul>
  )
}
