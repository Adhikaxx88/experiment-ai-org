const labels = {
  idle: 'Nusagent is waiting',
  planning: 'Nusagent is planning',
  editing: 'Nusagent is editing files',
  testing: 'Nusagent is checking tests',
  done: 'Nusagent has finished',
  error: 'Nusagent encountered a problem',
  asking: 'Nusagent is asking a question',
  stopped: 'Nusagent has stopped',
}

export type BotState = keyof typeof labels

export function Bot({ state, size = 'md' }: { state: BotState; size?: 'sm' | 'md' | 'lg' }) {
  return (
    <svg className="bot" data-state={state} data-size={size} role="img" aria-label={labels[state]}
      viewBox="0 0 88 80" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <g className="bot-shell">
        <path d="m27 61-2 6q4 3 10 0l2-6m12 0 1 6q5 2 10-1l-3-7" />
        <g className="bot-head">
          <path d="m40 23 3-10 7-4" fill="none" />
          <circle className="antenna-tip" cx="51" cy="8" r="4" />
          <path d="M16 42c0-13 6-20 18-21l16-1c11 0 17 6 19 18l1 9c1 10-5 16-16 17l-19 1c-12 0-19-5-19-15Z" />
          <g className="bot-face">
            {state === 'stopped' ? <path d="M29 42q3 4 7 0m12-1q3 4 7-1" fill="none" /> :
              <g className="bot-eyes" fill="currentColor" stroke="none">
                <circle cx="33" cy="40" r="3.2" /><circle cx="51" cy="39" r="3.2" />
              </g>}
            <path d={state === 'error' ? 'M39 51q3-4 7-1' : state === 'asking' ? 'M40 50q2-1 4-1' :
              state === 'stopped' ? 'M40 51h4' : 'M39 49q3 4 7-1'} fill="none" />
            {state === 'error' && <path d="m29 35 5-3m14 0 5 2" fill="none" />}
          </g>
          <path className="bot-detail" d="m21 47 4-1m33-1 4-1" />
        </g>
        {state === 'planning' ? <g className="bot-book">
          <path className="prop-fill" d="M33 54q8-2 15 3 5-6 14-6v17q-7 0-13 5-7-5-16-5Z" />
          <path d="m48 57 1 16m-12-13 6 1m10-2 5-2" fill="none" />
          <path d="M33 60q-8-4-7 2 1 5 7 4m29-8q6-4 6 1-1 5-6 5" />
        </g> : state === 'editing' ? <g>
          <path className="prop-fill" d="m25 62 38-3 8 9-48 4-3-3Z" />
          <path className="bot-detail" d="m30 66 29-3" />
          <path className="hand-left" d="M26 51q1 8 8 7 4 1 2 5-10 3-15-6" />
          <path className="hand-right" d="M60 49q0 6-6 7-5 1-3 5 11 2 15-8" />
        </g> : state === 'testing' ? <g>
          <path className="prop-fill" d="m43 46 31-2 1 20-31 2Z" />
          <path d="m59 65 1 5m-7 1 15-1" />
          <path className="bot-detail" d="m52 56 4 3 9-9" />
        </g> : state === 'done' ? <path className="bot-thumb" d="M63 47q6 0 9-7l1-6q6-2 5 9l4 1q3 1 1 6l-3 7q-2 4-8 2l-9-3Z" /> :
          <path d="M19 51q-6 2-4 8 3 3 7-2m43-8q7 0 7 6-2 4-7 0" />}
      </g>
      {state === 'asking' && <g className="question-mark">
        <path d="M66 15q0-5 5-5 6 0 5 5 0 2-4 4l-1 3" /><circle cx="71" cy="27" r="1.2" />
      </g>}
    </svg>
  )
}
