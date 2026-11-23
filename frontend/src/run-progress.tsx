import { AgentBot } from './agent-bot'
import { runLabels, sampleAgents, type PreviewRun, type RunState } from './preview'

type AgentStatus = 'waiting' | 'editing' | 'testing' | 'completed' | 'failed' | 'stopped'

function getAgentStatus(state: RunState, index: number): AgentStatus {
  if (state.status === 'completed') return 'completed'
  if (state.phase === 'planning') return 'waiting'
  if (state.phase === 'testing' && index === 0) return 'completed'
  if (state.status === 'running') return state.phase
  return state.status
}

function RunDetails({ state }: { state: RunState }) {
  const logs = ['Planning two subtasks.']
  if (state.phase !== 'planning') logs.push('Two agents started working in parallel.')
  if (state.phase === 'testing') logs.push('Started the email validation tests.')
  if (state.status === 'completed') logs.push('All tests passed.')
  if (state.status === 'stopped') logs.push('You stopped the run.')
  if (state.status === 'failed') logs.push(state.message)

  return (
    <details className="panel run-details">
      <summary>Details</summary>
      <div className="details-body">
        <h3>Subtasks</h3>
        <ul className="agent-list">
          {sampleAgents.map((agent, index) => {
            const status = getAgentStatus(state, index)
            return (
              <li key={agent.name} className="agent-row">
                <AgentBot stage={status} small />
                <div>
                  <p className="agent-name">{agent.name}</p>
                  <p className="agent-meta">
                    {agent.tier} tier
                    {status !== 'waiting' && ' · 0 retries'}
                    {status === 'completed' && ' · Evaluation passed'}
                  </p>
                </div>
                <span className="badge" data-status={status}>
                  {status === 'waiting' ? 'Waiting' : runLabels[status]}
                </span>
              </li>
            )
          })}
        </ul>
        <dl className="run-limits">
          <div><dt>Retry limit</dt><dd>1 retry per tier</dd></div>
          <div><dt>Budget limit</dt><dd>$0.50</dd></div>
          <div><dt>Usage</dt><dd>{state.phase === 'planning' ? '$0.00' : '$0.04'}</dd></div>
        </dl>
        <h3>Run log</h3>
        <ol className="run-log">
          {logs.map((log, index) => <li key={index}>{log}</li>)}
        </ol>
      </div>
    </details>
  )
}

export function RunProgress({
  run,
  state,
  onStop,
}: {
  run: PreviewRun | null
  state: RunState | null
  onStop: () => void
}) {
  const status = state?.status === 'running' ? state.phase : (state?.status ?? 'idle')
  const label = status === 'idle' ? 'Waiting for a task' : runLabels[status]

  return (
    <section className="activity" aria-labelledby="progress-title">
      <h2 id="progress-title">Progress</h2>
      <div className="panel progress-panel" data-status={status}>
        <AgentBot stage={status} />
        <div className="progress-copy">
          <div role="status" aria-label="Run status">
            <p className="progress-label">{label}</p>
            {status === 'editing' && <p className="editing-file">{sampleAgents[0].file}</p>}
          </div>
          {run && <p className="run-task">{run.task}</p>}
        </div>
        {state?.status === 'running' && (
          <button className="quiet-button stop-button" type="button" onClick={onStop}>
            <span className="stop-icon" aria-hidden="true" /> Stop run
          </button>
        )}
      </div>
      {run && state && <RunDetails key={run.id} state={state} />}
    </section>
  )
}
