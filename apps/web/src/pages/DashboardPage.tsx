import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'
import { dashboardQuery } from '../api/queries'
import AccuracyHeatmap, { AccuracyLegend } from '../components/AccuracyHeatmap'
import CalibrationChart from '../components/CalibrationChart'
import CostAccuracyChart from '../components/CostAccuracyChart'
import DatasetSplit from '../components/DatasetSplit'
import QueryState from '../components/QueryState'
import RoutingRates from '../components/RoutingRates'
import RunPicker from '../components/RunPicker'
import { DATASET_PARAM, hiddenConfigs, toggleConfig } from '../dashboard'

export default function DashboardPage() {
  const [params, setParams] = useSearchParams()
  const query = useQuery(dashboardQuery(params.get(DATASET_PARAM)))
  const hidden = hiddenConfigs(params)

  return (
    <>
      <h1>Dashboard</h1>
      <p className="muted page-lead">The latest run of each config on one dataset, side by side.</p>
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
              <div className="dashboard-toolbar">
                <label htmlFor="dataset">Dataset</label>
                <select
                  id="dataset"
                  name="dataset"
                  className="form-input"
                  translate="no"
                  value={dashboard.dataset}
                  // A new dataset has other configs, so what was hidden no longer applies.
                  onChange={(event) => setParams({ [DATASET_PARAM]: event.target.value })}
                >
                  {dashboard.datasets.map((dataset) => (
                    <option key={dataset} value={dataset}>
                      {dataset}
                    </option>
                  ))}
                </select>
              </div>
              <RunPicker
                runs={dashboard.runs}
                hidden={hidden}
                onToggle={(config) => setParams(toggleConfig(params, config), { replace: true })}
              />
              <section aria-labelledby="cost-title">
                <div className="section-head">
                  <h2 id="cost-title">Cost and accuracy</h2>
                </div>
                <CostAccuracyChart runs={dashboard.runs.filter((run) => !hidden.has(run.config_name))} />
              </section>
              <section aria-labelledby="rates-title">
                <div className="section-head">
                  <h2 id="rates-title">Escalation and review</h2>
                </div>
                <p className="muted">
                  What each config spends on the strong tier and on a reviewer’s time, and how many
                  wrong values still get through unflagged.
                </p>
                <RoutingRates runs={dashboard.runs.filter((run) => !hidden.has(run.config_name))} />
              </section>
              <section aria-labelledby="fields-title">
                <div className="section-head">
                  <h2 id="fields-title">Per-field accuracy</h2>
                  <AccuracyLegend />
                </div>
                <AccuracyHeatmap
                  caption={`Per-field accuracy of each included config on ${dashboard.dataset}`}
                  columns={dashboard.runs
                    .filter((run) => !hidden.has(run.config_name))
                    .map((run) => ({ key: run.config_name, header: run.config_name, run }))}
                />
              </section>
              <section aria-labelledby="calibration-title">
                <div className="section-head">
                  <h2 id="calibration-title">Calibration</h2>
                </div>
                <p className="muted">
                  Does confidence mean what it says? Fields grouped by confidence; a well
                  calibrated run’s bars meet the diagonal, and bars below it are overconfident.
                </p>
                <CalibrationChart runs={dashboard.runs.filter((run) => !hidden.has(run.config_name))} />
              </section>
              <DatasetSplit datasets={dashboard.datasets} />
            </div>
          )
        }
      </QueryState>
    </>
  )
}
