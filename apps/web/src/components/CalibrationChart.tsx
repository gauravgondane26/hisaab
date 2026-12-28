import { useState } from 'react'
import { formatPercent, percent } from '../accuracy'
import type { components } from '../api/schema'
import type { DashboardRun } from '../dashboard'
import { formatRatio } from '../format'

type Bucket = components['schemas']['CalibrationBucket']

const W = 720
const H = 300
// The threshold's label sits above the bar counts, so the top margin holds both.
const M = { top: 44, right: 24, bottom: 48, left: 52 }
const PLOT_W = W - M.left - M.right
const PLOT_H = H - M.top - M.bottom
const GAP = 2 // surface gap between adjacent bars, in viewBox units
const sx = (confidence: number) => M.left + confidence * PLOT_W
const sy = (pct: number) => M.top + (1 - pct / 100) * PLOT_H

function bucketLabel(b: Bucket): string {
  return Number(b.low) === 0 ? `Below ${b.high}` : `${b.low}–${b.high}`
}

/**
 * A reliability diagram for one run: each confidence bucket's bar spans its range on a linear
 * 0–1 axis and rises to the share of its fields that were correct. Well calibrated bars meet
 * the diagonal; bars below it are overconfident. Counts sit above the bars, and the table under
 * the chart carries every number.
 */
export default function CalibrationChart({ runs }: { runs: DashboardRun[] }) {
  const [picked, setPicked] = useState<string | null>(null)
  const [active, setActive] = useState<number | null>(null)
  const run =
    runs.find((r) => r.config_name === picked) ?? runs.find((r) => r.routing !== null) ?? runs[0]
  if (!run) return <p className="muted">No runs to show.</p>
  const threshold = run.routing !== null && run.config.threshold ? Number(run.config.threshold) : null
  const shown = active === null ? null : run.calibration[active]

  return (
    <div className="panel-card">
      <div className="panel-card-head">
        <h2 id="calibration-title">
          Calibration of{' '}
          <span className="mono" translate="no">
            {run.config_name}
          </span>
        </h2>
        <div className="dashboard-toolbar">
          <label htmlFor="calibration-run">Run</label>
          <select
            id="calibration-run"
            name="calibration-run"
            className="form-input"
            translate="no"
            value={run.config_name}
            onChange={(event) => {
              setPicked(event.target.value)
              setActive(null)
            }}
          >
            {runs.map((r) => (
              <option key={r.config_name} value={r.config_name}>
                {r.config_name}
              </option>
            ))}
          </select>
        </div>
      </div>
      <div className="calibration-layout">
        <figure className="chart">
          <ul className="chart-legend" aria-label="Legend">
            <li>
              <span className="key-bar" aria-hidden="true" />
              Share correct
            </li>
            <li>
              <span className="key-line" aria-hidden="true" />
              Ideal: accuracy equals confidence
            </li>
            {threshold !== null && (
              <li>
                <span className="key-threshold" aria-hidden="true" />
                Escalation threshold
              </li>
            )}
          </ul>
          <div className="chart-plot">
            <div className="chart-canvas">
              <svg
                viewBox={`0 0 ${W} ${H}`}
                role="group"
                aria-label={`Calibration of ${run.config_name}: share correct per confidence bucket`}
              >
                {[0, 25, 50, 75, 100].map((t) => (
                  <g key={t}>
                    <line className="chart-grid" x1={M.left} x2={W - M.right} y1={sy(t)} y2={sy(t)} />
                    <text className="chart-tick" x={M.left - 8} y={sy(t) + 4} textAnchor="end">
                      {t}%
                    </text>
                  </g>
                ))}
                {[0, 0.2, 0.4, 0.6, 0.8, 1].map((t) => (
                  <text key={t} className="chart-tick" x={sx(t)} y={H - M.bottom + 18} textAnchor="middle">
                    {t.toFixed(1)}
                  </text>
                ))}
                <text className="chart-axis" x={M.left + PLOT_W / 2} y={H - 8} textAnchor="middle">
                  Confidence
                </text>
                <text
                  className="chart-axis"
                  transform={`translate(14 ${M.top + PLOT_H / 2}) rotate(-90)`}
                  textAnchor="middle"
                >
                  Share correct
                </text>
                {run.calibration.map((b, i) => {
                  const x1 = sx(Number(b.low)) + GAP / 2
                  const x2 = sx(Number(b.high)) - GAP / 2
                  const p = percent(b.correct)
                  const label = describe(b)
                  return (
                    <g
                      key={b.low}
                      className="chart-bar"
                      tabIndex={0}
                      aria-label={label}
                      onPointerEnter={() => setActive(i)}
                      onPointerLeave={() => setActive(null)}
                      onFocus={() => setActive(i)}
                      onBlur={() => setActive(null)}
                    >
                      <rect className="chart-hit" x={x1} y={M.top} width={x2 - x1} height={PLOT_H} />
                      {p !== null && p > 0 && <path className="cal-bar" d={barPath(x1, x2, sy(p), sy(0))} />}
                      <text className="chart-count" x={(x1 + x2) / 2} y={(p === null ? sy(0) : sy(p)) - 6} textAnchor="middle">
                        {p === null ? 'no fields' : `n=${b.correct.total}`}
                      </text>
                    </g>
                  )
                })}
                <line className="chart-ideal" x1={sx(0)} y1={sy(0)} x2={sx(1)} y2={sy(100)} />
                {threshold !== null && (
                  <g>
                    <line className="chart-threshold" x1={sx(threshold)} x2={sx(threshold)} y1={20} y2={sy(0)} />
                    <text className="chart-tick" x={sx(threshold) + 4} y={14}>
                      threshold {run.config.threshold as string}
                    </text>
                  </g>
                )}
              </svg>
              {shown && (
                <div
                  className="chart-tooltip"
                  aria-hidden="true"
                  style={{
                    left: `${((sx(Number(shown.low)) + sx(Number(shown.high))) / 2 / W) * 100}%`,
                    top: `${(sy(percent(shown.correct) ?? 0) / H) * 100}%`,
                  }}
                >
                  <strong>{formatPercent(shown.correct)} correct</strong>
                  <span>
                    {shown.correct.hits} of {shown.correct.total} fields
                  </span>
                  <span className="muted">confidence {bucketLabel(shown)}</span>
                </div>
              )}
            </div>
          </div>
        </figure>
        <div className="calibration-side">
          <div className="table-wrap">
            <table className="table">
              <caption className="visually-hidden">Calibration buckets of {run.config_name}</caption>
              <thead>
                <tr>
                  <th scope="col">Confidence</th>
                  <th scope="col" className="num">
                    Fields
                  </th>
                  <th scope="col" className="num">
                    Share correct
                  </th>
                </tr>
              </thead>
              <tbody>
                {run.calibration.map((b) => (
                  <tr key={b.low}>
                    <th scope="row" className="mono">
                      {bucketLabel(b)}
                    </th>
                    <td className="num">{b.correct.total}</td>
                    <td className="num">{formatRatio(b.correct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="panel-card-note">
            Does confidence mean what it says? Well calibrated bars meet the diagonal; bars below it
            are overconfident.
          </p>
        </div>
      </div>
    </div>
  )
}

function describe(b: Bucket): string {
  const { hits, total } = b.correct
  return total === 0
    ? `Confidence ${bucketLabel(b)}: no fields`
    : `Confidence ${bucketLabel(b)}: ${hits} of ${total} fields correct (${formatPercent(b.correct)})`
}

/** A bar from the baseline with 4px rounded top corners (dataviz mark spec). */
function barPath(x1: number, x2: number, top: number, base: number): string {
  const r = Math.min(4, (x2 - x1) / 2, base - top)
  return `M${x1},${base} V${top + r} Q${x1},${top} ${x1 + r},${top} H${x2 - r} Q${x2},${top} ${x2},${top + r} V${base} Z`
}
