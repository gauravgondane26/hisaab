import { useState } from 'react'
import { formatRatio } from '../format'
import { accuracyDomain, bestValue, knee, logTicks, type Point, toPoints } from '../costAccuracy'
import type { DashboardRun } from '../dashboard'

// Plot geometry in viewBox units; the SVG scales to its container's width. Sized for the
// overview's half-width column, where one unit is about one pixel.
const W = 600
const H = 340
const M = { top: 20, right: 24, bottom: 52, left: 56 }
const PLOT_W = W - M.left - M.right
const PLOT_H = H - M.top - M.bottom
const CHAR_W = 6.7 // label width estimate per character at 11px Geist Mono
const LABEL_H = 14

type Placed = { point: Point; x: number; y: number; label: { x: number; y: number; anchor: 'start' | 'end' } }

/**
 * Cost per document (log x) against field accuracy for the included runs. The best-value line
 * joins runs nothing cheaper matches; the ringed point is the knee. Values are in the hover
 * and focus tooltip and in the runs table above (the chart's table view).
 */
export default function CostAccuracyChart({ runs }: { runs: DashboardRun[] }) {
  const [active, setActive] = useState<string | null>(null)
  const points = toPoints(runs)
  if (points.length === 0) return <p className="muted">No runs to plot.</p>

  const costs = points.map((p) => p.cost)
  const xLo = Math.min(...costs) / 1.5
  const xHi = Math.max(...costs) * 1.5
  const y = accuracyDomain(points.map((p) => p.accuracy))
  const sx = (cost: number) => M.left + ((Math.log10(cost) - Math.log10(xLo)) / (Math.log10(xHi) - Math.log10(xLo))) * PLOT_W
  const sy = (acc: number) => M.top + (1 - (acc - y.lo) / (y.hi - y.lo)) * PLOT_H
  const yTicks: number[] = []
  for (let t = y.lo; t <= y.hi + 1e-9; t += y.step) yTicks.push(t)

  const frontier = bestValue(points)
  const kneePoint = knee(points)
  const placed = placeLabels(points.map((p) => ({ point: p, x: sx(p.cost), y: sy(p.accuracy) })))
  const shown = placed.find((p) => p.point.config === active)

  return (
    <figure className="chart">
      <ul className="chart-legend" aria-label="Legend">
        <li>
          <span className="key-dot ca-single" aria-hidden="true" />
          Single tier
        </li>
        <li>
          <span className="key-dot ca-cascade" aria-hidden="true" />
          Cascade
        </li>
        <li>
          <span className="key-line" aria-hidden="true" />
          Best value
        </li>
        <li>
          <span className="key-ring" aria-hidden="true" />
          Knee: cheapest at the top accuracy
        </li>
      </ul>
      <div className="chart-plot">
        <div className="chart-canvas">
          <svg viewBox={`0 0 ${W} ${H}`} role="group" aria-label="Cost per document against field accuracy">
            {yTicks.map((t) => (
              <g key={t}>
                <line className="chart-grid" x1={M.left} x2={W - M.right} y1={sy(t)} y2={sy(t)} />
                <text className="chart-tick" x={M.left - 8} y={sy(t) + 4} textAnchor="end">
                  {t}%
                </text>
              </g>
            ))}
            {logTicks(xLo, xHi).map((t) => (
              <g key={t}>
                <line className="chart-grid" x1={sx(t)} x2={sx(t)} y1={M.top} y2={H - M.bottom} />
                <text className="chart-tick" x={sx(t)} y={H - M.bottom + 18} textAnchor="middle">
                  ${t}
                </text>
              </g>
            ))}
            <text className="chart-axis" x={M.left + PLOT_W / 2} y={H - 10} textAnchor="middle">
              Cost per document (log scale)
            </text>
            <text
              className="chart-axis"
              transform={`translate(14 ${M.top + PLOT_H / 2}) rotate(-90)`}
              textAnchor="middle"
            >
              Field accuracy
            </text>
            <polyline
              className="chart-frontier"
              points={frontier.map((p) => `${sx(p.cost)},${sy(p.accuracy)}`).join(' ')}
            />
            {placed.map(({ point, x, y: py, label }) => (
              <g
                key={point.config}
                className="chart-point"
                tabIndex={0}
                aria-label={describe(point, point === kneePoint)}
                onPointerEnter={() => setActive(point.config)}
                onPointerLeave={() => setActive(null)}
                onFocus={() => setActive(point.config)}
                onBlur={() => setActive(null)}
              >
                <circle className="chart-hit" cx={x} cy={py} r={14} />
                {point === kneePoint && <circle className="chart-knee" cx={x} cy={py} r={11} />}
                <circle className={point.cascade ? 'ca-cascade' : 'ca-single'} cx={x} cy={py} r={6} />
                <text className="chart-label" x={label.x} y={label.y} textAnchor={label.anchor}>
                  {point.config}
                </text>
              </g>
            ))}
          </svg>
          {shown && (
            <div
              className="chart-tooltip"
              aria-hidden="true" // each point's aria-label already says all of this
              style={{ left: `${(shown.x / W) * 100}%`, top: `${(shown.y / H) * 100}%` }}
            >
              <strong>{formatRatio(shown.point.run.scalar_accuracy)}</strong>
              <span>${shown.point.run.cost_per_document_usd} per document</span>
              {shown.point.run.routing && (
                <span>{formatRatio(shown.point.run.routing.review_documents)} documents to review</span>
              )}
              <span className="muted">
                {shown.point.config}, run {shown.point.run.id}
                {shown.point === kneePoint ? ' · knee' : ''}
              </span>
            </div>
          )}
        </div>
      </div>
    </figure>
  )
}

function describe(p: Point, isKnee: boolean): string {
  const review = p.run.routing ? `, ${formatRatio(p.run.routing.review_documents)} documents to review` : ''
  return `${p.config}: ${formatRatio(p.run.scalar_accuracy)} field accuracy at $${p.run.cost_per_document_usd} per document${review}${isKnee ? '; the knee' : ''}`
}

/** Greedy label placement: right of the point, else left, above or below, avoiding labels
 * already placed and the plot's edges. Falls back to the right. */
function placeLabels(items: { point: Point; x: number; y: number }[]): Placed[] {
  // Every point (and the knee ring around one) is an obstacle, not just the labels so far.
  const boxes = items.map((i) => ({ x1: i.x - 12, x2: i.x + 12, y1: i.y - 12, y2: i.y + 12 }))
  const sorted = [...items].sort((a, b) => a.y - b.y || a.x - b.x)
  return sorted.map((item) => {
    const w = item.point.config.length * CHAR_W
    const options: Placed['label'][] = [
      { x: item.x + 15, y: item.y + 4, anchor: 'start' },
      { x: item.x - 15, y: item.y + 4, anchor: 'end' },
      { x: item.x - w / 2, y: item.y - 16, anchor: 'start' },
      { x: item.x - w / 2, y: item.y + 26, anchor: 'start' },
    ]
    const box = (o: Placed['label']) => {
      const x1 = o.anchor === 'start' ? o.x : o.x - w
      return { x1, x2: x1 + w, y1: o.y - LABEL_H + 3, y2: o.y + 3 }
    }
    const fits = (b: ReturnType<typeof box>) =>
      b.x1 >= M.left && b.x2 <= W - M.right && b.y1 >= 0 && b.y2 <= H - M.bottom &&
      boxes.every((o) => b.x2 < o.x1 || b.x1 > o.x2 || b.y2 < o.y1 || b.y1 > o.y2)
    const label = options.find((o) => fits(box(o))) ?? options[0]
    boxes.push(box(label))
    return { ...item, label }
  })
}
