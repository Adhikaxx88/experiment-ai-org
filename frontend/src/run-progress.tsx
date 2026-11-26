import { Bot, type BotState } from './bot'
import { getAgents, getCost, getLog, phases, retryPerTier, runLabels, sampleAgents, sampleBudget, usd, type PreviewRun, type RunState } from './preview'

const pose = {
  idle: 'idle', waiting: 'idle', reported: 'idle', clarifying: 'asking',
  planning: 'planning', editing: 'editing', testing: 'testing',
  completed: 'done', failed: 'error', stopped: 'stopped',
} satisfies Record<keyof typeof runLabels | 'idle' | 'waiting', BotState>

function RunDetails({ run, state, parent }: { run: PreviewRun; state: RunState; parent?: PreviewRun }) {
  return (
    <details className="panel run-details">
      <summary>Details</summary>
      <div className="details-body">
        {parent && <p>Parent run · <a className="text-link" href={'#run/' + encodeURIComponent(parent.id)}>{parent.task}</a></p>}
        {state.status === 'reported' ? <p>Waiting for the orchestrator to assign this task.</p> : <>
          <h3>Subagents</h3>
          <ul className="agent-list">
            {getAgents(run, state).map(({ status, ...agent }) => (
              <li key={agent.name} className="agent-row">
                <Bot state={pose[status]} size="sm" />
                <div>
                  <p className="agent-name">{agent.name}</p>
                  <p className="agent-meta">
                    {agent.tier} tier · {agent.tiers.length} {agent.tiers.length === 1 ? 'attempt' : 'attempts'}
                  </p>
                  <p className="agent-meta">{agent.evaluator} · {agent.evaluation}</p>
                  {agent.tiers.length > 1 && <p className="agent-meta">Attempts · {agent.tiers.join(' → ')}</p>}
                </div>
                <span className="badge" data-status={status}>
                  {status === 'waiting' ? 'Waiting' : runLabels[status]}
                </span>
              </li>
            ))}
          </ul>
          <dl className="run-limits">
            <div><dt>Retry limit</dt><dd>{retryPerTier} {retryPerTier === 1 ? 'retry' : 'retries'} per tier</dd></div>
            <div><dt>Budget limit</dt><dd>{usd(sampleBudget)}</dd></div>
            <div><dt>Usage</dt><dd>{usd(getCost(run, state).total)}</dd></div>
          </dl>
        </>}
        <h3>Run log</h3>
        <ol className="run-log">
          {getLog(run, state).map(log => <li key={log}>{log}</li>)}
        </ol>
      </div>
    </details>
  )
}

export function RunProgress({
  run,
  state,
  parent,
}: {
  run: PreviewRun | null
  state: RunState | null
  parent?: PreviewRun
}) {
  const status = state?.status === 'running' ? state.phase : (state?.status ?? 'idle')
  const label = status === 'idle' ? 'Waiting for a task' : runLabels[status]
  const finishedPhases = state?.status === 'completed' ? phases.length : state ? phases.indexOf(state.phase) : 0

  return (
    <section className="activity" aria-labelledby="progress-title">
      <h2 id="progress-title">Progress</h2>
      <div className="panel progress-panel" data-status={status}>
        <div className="bot-stage"><Bot state={pose[status]} size="lg" /></div>
        <div className="progress-copy">
          <div role="status" aria-live="polite" aria-atomic="true" aria-label="Run status">
            <p className="progress-label">{label}</p>
            {status === 'editing' && <p className="editing-file">{sampleAgents[0].file}</p>}
          </div>
          {run && state?.status !== 'running' && <p className="run-task">{run.task}</p>}
          {state && state.status !== 'reported' && (
            <div className="phase-track" role="progressbar" aria-label="Run progress" aria-valuemin={0}
              aria-valuemax={phases.length} aria-valuenow={finishedPhases} aria-valuetext={label}>
              {phases.map((phase, index) => <span key={phase} data-mark={index < finishedPhases ? 'passed' :
                state.status === 'running' && phase === state.phase ? 'current' : undefined} />)}
            </div>
          )}
        </div>
      </div>
      {run && state && <RunDetails key={run.id} run={run} state={state} parent={parent} />}
    </section>
  )
}
