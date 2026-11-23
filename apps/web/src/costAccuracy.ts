import { percent } from './accuracy'
import type { DashboardRun } from './dashboard'

export type Point = {
  run: DashboardRun
  config: string
  cost: number // dollars per document, as a number for positioning only; text shows the Decimal string
  accuracy: number // scalar field accuracy, percent
  cascade: boolean
}

export function toPoints(runs: DashboardRun[]): Point[] {
  return runs.flatMap((run) => {
    const accuracy = percent(run.scalar_accuracy)
    const cost = Number(run.cost_per_document_usd)
    if (accuracy === null || !(cost > 0)) return [] // nothing to place on a log axis
    return [{ run, config: run.config_name, cost, accuracy, cascade: run.routing !== null }]
  })
}

/** Runs no other run beats on both cost and accuracy, cheapest first: what each extra dollar
 * buys. A run is dropped when a cheaper (or equal-cost) run is at least as accurate. */
export function bestValue(points: Point[]): Point[] {
  const sorted = [...points].sort((a, b) => a.cost - b.cost || b.accuracy - a.accuracy)
  const frontier: Point[] = []
  for (const p of sorted) {
    if (frontier.length === 0 || p.accuracy > frontier[frontier.length - 1].accuracy) frontier.push(p)
  }
  return frontier
}

/** The knee, as docs/results.md defines it: the cheapest run at the top accuracy, the point
 * where extra spend stops buying accuracy. That is the last best-value run. */
export function knee(points: Point[]): Point | null {
  const frontier = bestValue(points)
  return frontier.length ? frontier[frontier.length - 1] : null
}

/** Log-axis ticks at 1, 2 and 5 times powers of ten covering [lo, hi]. */
export function logTicks(lo: number, hi: number): number[] {
  const ticks: number[] = []
  for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) {
    for (const m of [1, 2, 5]) {
      const t = m * 10 ** e
      if (t >= lo && t <= hi) ticks.push(Number(t.toPrecision(1)))
    }
  }
  return ticks
}

/** A y domain padded around the data, snapped to a 1/2/5/10 step, capped at 100. */
export function accuracyDomain(values: number[]): { lo: number; hi: number; step: number } {
  const min = Math.min(...values)
  const max = Math.max(...values)
  const span = Math.max(max - min, 2)
  const step = [1, 2, 5, 10, 20].find((s) => span / s <= 6) ?? 20
  const lo = Math.max(0, Math.floor((min - step / 2) / step) * step)
  const hi = Math.min(100, Math.ceil((max + step / 2) / step) * step)
  return { lo, hi, step }
}
