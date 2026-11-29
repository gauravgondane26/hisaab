import type { DashboardRun } from '../dashboard'

type Props = {
  runs: DashboardRun[]
  hidden: Set<string>
  onToggle: (config: string) => void
}

/** One chip per config; unchecking one leaves it out of every part of the dashboard. */
export default function ConfigFilter({ runs, hidden, onToggle }: Props) {
  const shown = runs.filter((run) => !hidden.has(run.config_name)).length
  return (
    <fieldset className="config-filter">
      <legend className="visually-hidden">Configs to compare</legend>
      {runs.map((run) => (
        <label key={run.id} className="chip" translate="no">
          <input
            type="checkbox"
            checked={!hidden.has(run.config_name)}
            onChange={() => onToggle(run.config_name)}
          />
          {run.config_name}
        </label>
      ))}
      <span className="muted config-count" role="status">
        Comparing {shown} of {runs.length}
      </span>
    </fieldset>
  )
}
