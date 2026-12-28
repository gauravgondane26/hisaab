import type { components } from './api/schema'

export type DashboardRun = components['schemas']['EvalRunDetail']

/** URL search params the dashboard keeps its view in, so a view can be shared. */
export const DATASET_PARAM = 'dataset'
const HIDE_PARAM = 'hide' // comma-separated config names left out of the comparison
const VIEW_PARAM = 'view'

/** The dashboard's parts, one shown at a time; the first is the default. */
export const VIEWS = [
  { id: 'overview', label: 'Overview' },
  { id: 'routing', label: 'Escalation and review' },
  { id: 'fields', label: 'Per-field accuracy' },
  { id: 'calibration', label: 'Calibration' },
  { id: 'datasets', label: 'Across datasets' },
] as const

export type View = (typeof VIEWS)[number]['id']

export function currentView(params: URLSearchParams): View {
  const view = params.get(VIEW_PARAM)
  return VIEWS.find((v) => v.id === view)?.id ?? VIEWS[0].id
}

/** The params showing `view`; the default view keeps the URL bare. */
export function withView(params: URLSearchParams, view: View): URLSearchParams {
  const next = new URLSearchParams(params)
  if (view === VIEWS[0].id) next.delete(VIEW_PARAM)
  else next.set(VIEW_PARAM, view)
  return next
}

export function hiddenConfigs(params: URLSearchParams): Set<string> {
  return new Set((params.get(HIDE_PARAM) ?? '').split(',').filter(Boolean))
}

/** The params with `config` shown or hidden; drops `hide` once nothing is hidden. */
export function toggleConfig(params: URLSearchParams, config: string): URLSearchParams {
  const hidden = hiddenConfigs(params)
  if (hidden.has(config)) hidden.delete(config)
  else hidden.add(config)
  const next = new URLSearchParams(params)
  if (hidden.size) next.set(HIDE_PARAM, [...hidden].sort().join(','))
  else next.delete(HIDE_PARAM)
  return next
}

/** A run recorded from a working tree with uncommitted changes (`make eval` appends -dirty). */
export function isDirty(run: DashboardRun): boolean {
  return run.git_sha.endsWith('-dirty')
}

// The router decides per field for every check but line_items_sum (eval_runs.ROUTED_CHECKS).
const UNROUTED = new Set(['line_items_sum'])

/** Wrong values nobody was told to look at. A cascade reports it; a single-tier run flags
 * nothing, so every wrong routed field counts. */
export function wrongUnflagged(run: DashboardRun): number {
  if (run.routing) return run.routing.wrong_unflagged
  return run.fields
    .filter((f) => !UNROUTED.has(f.field_name))
    .reduce((n, f) => n + f.correct.total - f.correct.hits, 0)
}
