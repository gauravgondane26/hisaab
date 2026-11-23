import { useQueries } from '@tanstack/react-query'
import { useState } from 'react'
import { type DatasetGroup, datasetGroup, GROUP_LABELS } from '../accuracy'
import { dashboardQuery } from '../api/queries'
import AccuracyHeatmap, { type HeatmapColumn, type HeatmapGroup } from './AccuracyHeatmap'

const GROUP_ORDER: DatasetGroup[] = ['synthetic', 'public', 'reviewed']
const DEFAULT_CONFIG = 'cheap-only'

/**
 * One config's per-field accuracy on every dataset, synthetic beside public and reviewed:
 * synthetic data flatters models (PLAN.md section 10), so the split is reported, not averaged.
 */
export default function DatasetSplit({ datasets }: { datasets: string[] }) {
  const results = useQueries({ queries: datasets.map((dataset) => dashboardQuery(dataset)) })
  const byDataset = new Map(
    results.flatMap((r) => (r.data?.dataset ? [[r.data.dataset, r.data] as const] : [])),
  )
  const configs = [...new Set([...byDataset.values()].flatMap((d) => d.runs.map((r) => r.config_name)))].sort()
  const [picked, setPicked] = useState<string | null>(null)
  const config = picked ?? (configs.includes(DEFAULT_CONFIG) ? DEFAULT_CONFIG : configs[0])

  const ordered = GROUP_ORDER.flatMap((group) => datasets.filter((d) => datasetGroup(d) === group))
  const columns: HeatmapColumn[] = ordered.map((dataset) => ({
    key: dataset,
    header: dataset,
    run: byDataset.get(dataset)?.runs.find((r) => r.config_name === config),
  }))
  const groups: HeatmapGroup[] = GROUP_ORDER.map((group) => ({
    label: GROUP_LABELS[group],
    span: ordered.filter((d) => datasetGroup(d) === group).length,
  })).filter((g) => g.span > 0)
  const loading = results.some((r) => r.isPending)
  const failed = results.filter((r) => r.isError).length
  const hasPublic = ordered.some((d) => datasetGroup(d) === 'public')

  return (
    <section aria-labelledby="split-title">
      <div className="section-head">
        <h2 id="split-title">Synthetic and public data</h2>
        {config && (
          <div className="dashboard-toolbar">
            <label htmlFor="split-config">Config</label>
            <select
              id="split-config"
              name="split-config"
              className="form-input"
              translate="no"
              value={config}
              onChange={(event) => setPicked(event.target.value)}
            >
              {configs.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>
      <p className="muted">
        Each dataset’s latest run of this config. Synthetic invoices flatter models, so accuracy
        on public and real invoices is reported on its own.
      </p>
      {loading ? (
        <p role="status" className="muted">
          Loading every dataset…
        </p>
      ) : (
        <>
          <AccuracyHeatmap
            caption={`Per-field accuracy of ${config} on each dataset`}
            columns={columns}
            groups={groups}
          />
          {failed > 0 && (
            <p className="error-text">
              {failed} dataset{failed === 1 ? '' : 's'} couldn’t be loaded.
            </p>
          )}
          {!hasPublic && (
            <p className="muted split-note">
              No public or real invoices have an eval run yet. They go in{' '}
              <code>eval/datasets/external/</code> or the gitignored <code>private/</code>, and
              get a column here once evaluated.
            </p>
          )}
        </>
      )}
    </section>
  )
}
