import { useQuery } from '@tanstack/react-query'
import { type KeyboardEvent, useRef } from 'react'
import { Link, useSearchParams } from 'react-router'
import { formatPercent } from '../accuracy'
import { dashboardQuery } from '../api/queries'
import AccuracyHeatmap, { AccuracyLegend } from '../components/AccuracyHeatmap'
import CalibrationChart from '../components/CalibrationChart'
import ConfigFilter from '../components/ConfigFilter'
import CostAccuracyChart from '../components/CostAccuracyChart'
import DatasetSplit from '../components/DatasetSplit'
import QueryState from '../components/QueryState'
import RoutingRates from '../components/RoutingRates'
import RunTable from '../components/RunTable'
import { knee, toPoints } from '../costAccuracy'
import {
  DATASET_PARAM,
  type DashboardRun,
  currentView,
  hiddenConfigs,
  toggleConfig,
  type View,
  VIEWS,
  withView,
} from '../dashboard'

export default function DashboardPage() {
  const [params, setParams] = useSearchParams()
  const query = useQuery(dashboardQuery(params.get(DATASET_PARAM)))
  const hidden = hiddenConfigs(params)
  const view = currentView(params)
  // The runs every part compares: the filter's checked ones.
  const included = (query.data?.runs ?? []).filter((run) => !hidden.has(run.config_name))

  return (
    <>
      <h1>Dashboard</h1>
      <QueryState
        query={query}
        label="the dashboard"
        notFound={
          <p>
            No eval runs on that dataset. <Link to="/dashboard">Show the default dataset</Link>
          </p>
        }
      >
        {(dashboard) =>
          dashboard.dataset === null ? (
            <p className="muted">
              No eval runs yet. Run one with <code>make eval CONFIG=…</code> and it shows up here.
            </p>
          ) : (
            <div className="dashboard" aria-busy={query.isPlaceholderData}>
              <div className="dashboard-filters">
                <div className="dashboard-toolbar">
                  <label htmlFor="dataset">Dataset</label>
                  <select
                    id="dataset"
                    name="dataset"
                    className="form-input"
                    translate="no"
                    value={dashboard.dataset}
                    // A new dataset has other configs, so what was hidden no longer applies.
                    onChange={(event) =>
                      setParams(withView(new URLSearchParams({ [DATASET_PARAM]: event.target.value }), view))
                    }
                  >
                    {dashboard.datasets.map((dataset) => (
                      <option key={dataset} value={dataset}>
                        {dataset}
                      </option>
                    ))}
                  </select>
                </div>
                <ConfigFilter
                  runs={dashboard.runs}
                  hidden={hidden}
                  onToggle={(config) => setParams(toggleConfig(params, config), { replace: true })}
                />
              </div>
              <Headline runs={included} />
              <Tabs view={view} onSelect={(next) => setParams(withView(params, next), { replace: true })} />
              <div
                className="dashboard-panel"
                role="tabpanel"
                id="dashboard-panel"
                aria-labelledby={`tab-${view}`}
                tabIndex={0}
              >
                {view === 'overview' && (
                  <div className="panel-card overview">
                    <section aria-labelledby="runs-title">
                      <h2 id="runs-title" className="panel-card-head">
                        Runs
                      </h2>
                      <RunTable runs={included} />
                      <p className="panel-card-note">
                        <strong>Field acc.</strong> fields read right · <strong>Doc acc.</strong>{' '}
                        documents with every field right · <strong>To review</strong> documents
                        sent to a person · <strong>Unflagged</strong> wrong values nobody was told
                        to check. Hover a number for its counts.
                      </p>
                    </section>
                    <section aria-labelledby="cost-title">
                      <h2 id="cost-title" className="panel-card-head">
                        Cost and accuracy
                      </h2>
                      <CostAccuracyChart runs={included} />
                    </section>
                  </div>
                )}
                {view === 'routing' && (
                  <>
                    <p className="muted panel-lead">
                      What each config spends on the strong tier and on a reviewer’s time, and how
                      many wrong values still get through unflagged.
                    </p>
                    <RoutingRates runs={included} />
                  </>
                )}
                {view === 'fields' && (
                  <>
                    <div className="section-head">
                      <p className="muted">Share of documents each field was read correctly in.</p>
                      <AccuracyLegend />
                    </div>
                    <AccuracyHeatmap
                      caption={`Per-field accuracy of each included config on ${dashboard.dataset}`}
                      columns={included.map((run) => ({ key: run.config_name, header: run.config_name, run }))}
                    />
                  </>
                )}
                {view === 'calibration' && <CalibrationChart runs={included} />}
                {view === 'datasets' && <DatasetSplit datasets={dashboard.datasets} />}
              </div>
            </div>
          )
        }
      </QueryState>
    </>
  )
}

/** The one-line answer: the knee of the compared runs (docs/results.md's definition). */
function Headline({ runs }: { runs: DashboardRun[] }) {
  const best = knee(toPoints(runs))
  if (!best) return null
  const review = best.run.routing?.review_documents
  return (
    <p className="dashboard-headline">
      <span className="muted">Cheapest at the top accuracy:</span>{' '}
      <strong className="mono" translate="no">
        {best.config}
      </strong>
      , {formatPercent(best.run.scalar_accuracy)} of fields right at ${best.run.cost_per_document_usd} per
      document{review ? `, ${formatPercent(review)} of documents sent to review` : ''}.
    </p>
  )
}

/** Buttons that split the dashboard into parts; arrow keys move between them (ARIA tabs). */
function Tabs({ view, onSelect }: { view: View; onSelect: (view: View) => void }) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])
  const onKeyDown = (event: KeyboardEvent, index: number) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key]
    const target =
      step !== undefined
        ? (index + step + VIEWS.length) % VIEWS.length
        : event.key === 'Home'
          ? 0
          : event.key === 'End'
            ? VIEWS.length - 1
            : null
    if (target === null) return
    event.preventDefault()
    onSelect(VIEWS[target].id)
    refs.current[target]?.focus()
  }
  return (
    <div className="dashboard-tabs" role="tablist" aria-label="Dashboard parts">
      {VIEWS.map((v, i) => (
        <button
          key={v.id}
          ref={(el) => {
            refs.current[i] = el
          }}
          type="button"
          role="tab"
          id={`tab-${v.id}`}
          aria-selected={v.id === view}
          aria-controls="dashboard-panel"
          tabIndex={v.id === view ? 0 : -1}
          className="dashboard-tab"
          onClick={() => onSelect(v.id)}
          onKeyDown={(event) => onKeyDown(event, i)}
        >
          {v.label}
        </button>
      ))}
    </div>
  )
}
