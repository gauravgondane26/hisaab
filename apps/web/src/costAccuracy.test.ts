import { describe, expect, test } from 'vitest'
import { accuracyDomain, bestValue, knee, logTicks, type Point } from './costAccuracy'

const p = (config: string, cost: number, accuracy: number): Point =>
  ({ config, cost, accuracy, cascade: config.startsWith('cascade') }) as Point

// synthetic-v1 after the decision-012 re-runs (runs 45, 35, 46, 47, 30, 3, 12)
const v1 = [
  p('cascade-0.6', 0.001391, 100),
  p('cascade-0.7', 0.003114, 100),
  p('cascade-0.8', 0.004588, 100),
  p('cascade-0.9', 0.008099, 99.5),
  p('cheap-only', 0.000576, 99.1),
  p('cheap-only-norepair', 0.000579, 92.7),
  p('strong-only', 0.007099, 99.1),
]

describe('cost vs accuracy', () => {
  test('best value keeps only runs nothing cheaper matches', () => {
    expect(bestValue(v1).map((x) => x.config)).toEqual(['cheap-only', 'cascade-0.6'])
  })

  test('the knee is the cheapest run at the top accuracy', () => {
    expect(knee(v1)?.config).toBe('cascade-0.6')
    // synthetic-scan: every config ties at 99.1%, so the cheapest wins (docs/results.md)
    expect(knee([p('cheap-only', 0.000657, 99.1), p('cascade-0.6', 0.00307, 99.1)])?.config).toBe('cheap-only')
    expect(knee([])).toBeNull()
  })

  test('log ticks step 1, 2, 5', () => {
    expect(logTicks(0.0005, 0.012)).toEqual([0.0005, 0.001, 0.002, 0.005, 0.01])
  })

  test('the accuracy domain pads the data and stops at 100', () => {
    expect(accuracyDomain([92.7, 100])).toEqual({ lo: 90, hi: 100, step: 2 })
    expect(accuracyDomain([53.2, 60.9])).toEqual({ lo: 52, hi: 62, step: 2 })
  })
})
