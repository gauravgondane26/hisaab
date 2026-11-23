import type { DashboardRun } from '../dashboard'

/** An eval run as GET /eval/dashboard serves it, with defaults a test can override. */
export function run(id: number, config: string, extra: Partial<DashboardRun> = {}): DashboardRun {
  return {
    id,
    config_name: config,
    dataset: 'synthetic-v1',
    git_sha: 'abc123',
    created_at: '2026-11-23T10:00:00Z',
    document_count: 20,
    total_cost_usd: '0.027820',
    cost_per_document_usd: '0.001391',
    scalar_accuracy: { hits: 220, total: 220 },
    document_accuracy: { hits: 20, total: 20 },
    config: { name: config },
    cost_by_tier: null,
    routing: null,
    fields: [],
    calibration: [],
    ...extra,
  }
}
