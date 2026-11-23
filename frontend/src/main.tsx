import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { getRunState, isPreviewRunKey, readPreviewRuns, savePreviewRun, type PreviewRun } from './preview'
import { RunProgress } from './run-progress'
import { RunResult } from './run-result'
import './styles.css'

const themes = ['system', 'light', 'dark'] as const
type Theme = (typeof themes)[number]
type BackendStatus = 'checking' | 'connected' | 'unavailable'

const backendLabels: Record<BackendStatus, string> = {
  checking: 'Checking backend',
  connected: 'Backend connected',
  unavailable: 'Backend offline',
}

const runDate = new Intl.DateTimeFormat('en', { dateStyle: 'medium', timeStyle: 'short' })

function getTheme(): Theme {
  try {
    const saved = localStorage.getItem('nusa.theme')
    return themes.find((theme) => theme === saved) ?? 'system'
  } catch {
    return 'system'
  }
}

function ThemePicker() {
  const [theme, setTheme] = useState(getTheme)

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme
    try {
      localStorage.setItem('nusa.theme', theme)
    } catch {
      // The theme still applies when browser storage is disabled.
    }
  }, [theme])

  return (
    <div className="theme-picker" role="group" aria-label="Theme">
      {themes.map((choice) => (
        <button
          key={choice}
          type="button"
          aria-pressed={choice === theme}
          onClick={() => setTheme(choice)}
        >
          {choice[0].toUpperCase() + choice.slice(1)}
        </button>
      ))}
    </div>
  )
}

function BackendStatusLabel() {
  const [status, setStatus] = useState<BackendStatus>('checking')

  useEffect(() => {
    const controller = new AbortController()

    async function checkBackend() {
      const response = await fetch('/api/health', { signal: controller.signal })
      const body: unknown = response.ok ? await response.json() : null
      const connected =
        typeof body === 'object' && body !== null && 'status' in body && body.status === 'ok'
      if (!controller.signal.aborted) setStatus(connected ? 'connected' : 'unavailable')
    }

    void checkBackend().catch(() => {
      if (!controller.signal.aborted) setStatus('unavailable')
    })

    return () => controller.abort()
  }, [])

  return (
    <p className="backend-status" data-status={status} role="status">
      <span className="status-dot" aria-hidden="true" />
      {backendLabels[status]}
    </p>
  )
}

function App() {
  const [historyOpen, setHistoryOpen] = useState(() => matchMedia('(min-width: 721px)').matches)
  const [runs, setRuns] = useState(readPreviewRuns)
  const [selectedId, setSelectedId] = useState<string | null>(() => runs[0]?.id ?? null)
  const [task, setTask] = useState('')
  const [now, setNow] = useState(Date.now)
  const taskInput = useRef<HTMLTextAreaElement>(null)
  const selected = runs.find(({ id }) => id === selectedId) ?? null
  const state = selected ? getRunState(selected, now) : null
  const nextUpdate = state?.status === 'running' ? state.nextAt : null
  const running = nextUpdate !== null

  useEffect(() => {
    if (nextUpdate === null) return
    const timer = window.setTimeout(() => setNow(Date.now()), Math.max(0, nextUpdate - Date.now()) + 10)
    return () => window.clearTimeout(timer)
  }, [nextUpdate])

  useEffect(() => {
    function syncRuns(event: StorageEvent) {
      if (event.key === null || isPreviewRunKey(event.key)) {
        setRuns(readPreviewRuns())
        setNow(Date.now())
      }
    }
    window.addEventListener('storage', syncRuns)
    return () => window.removeEventListener('storage', syncRuns)
  }, [])

  function selectRun(run?: PreviewRun) {
    setSelectedId(run?.id ?? null)
    setTask('')
    setNow(Date.now())
    if (matchMedia('(max-width: 720px)').matches) setHistoryOpen(false)
    taskInput.current?.focus()
  }

  function startRun(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const goal = task.trim()
    if (!goal || running) return

    const id = crypto.randomUUID()
    const startedAt = Date.now()
    const run = { id, sessionId: selected?.sessionId ?? id, task: goal, startedAt }
    savePreviewRun(run)
    setRuns((previous) => [run, ...previous])
    setSelectedId(run.id)
    setNow(startedAt)
    setTask('')
  }

  function stopRun() {
    if (!selected) return
    const at = Date.now()
    setNow(at)
    if (getRunState(selected, at).status !== 'running') return

    const stopped: PreviewRun = { ...selected, end: { status: 'stopped', at } }
    savePreviewRun(stopped)
    setRuns((previous) => previous.map((run) => run.id === stopped.id ? stopped : run))
  }

  return (
    <div className="app" data-history-open={historyOpen}>
      <aside className="sidebar" id="history" aria-labelledby="history-title" hidden={!historyOpen}>
        <div className="brand">
          <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
          Nusa
        </div>
        <div className="sidebar-body">
          <button className="quiet-button new-session" type="button" onClick={() => selectRun()} disabled={running}>
            <span aria-hidden="true">+</span> New session
          </button>
          <h2 id="history-title">History</h2>
          {runs.length === 0 ? <p className="empty-history">No runs yet.</p> : (
            <ul className="history-list">
              {runs.map((run) => (
                <li key={run.id}>
                  <button
                    type="button"
                    className="history-item"
                    aria-current={run.id === selectedId ? 'true' : undefined}
                    disabled={running}
                    onClick={() => selectRun(run)}
                  >
                    <span className="history-task">{run.task}</span>
                    <time dateTime={new Date(run.startedAt).toISOString()}>{runDate.format(run.startedAt)}</time>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <BackendStatusLabel />
      </aside>

      <div className="workspace">
        <header className="topbar">
          <div className="workspace-name">
            <button
              className="icon-button"
              type="button"
              aria-label={historyOpen ? 'Hide history' : 'Show history'}
              aria-controls="history"
              aria-expanded={historyOpen}
              onClick={() => setHistoryOpen(!historyOpen)}
            >
              <span className="sidebar-icon" aria-hidden="true" />
            </button>
            <span className="workspace-divider" aria-hidden="true" />
            <span className="folder-icon" aria-hidden="true" />
            <span className="sr-only">Repository</span>
            <span>nusa</span>
          </div>
          <ThemePicker />
        </header>

        <main className="main">
          <div className="intro">
            <div className="preview-label">
              <span className="badge">Preview</span>
              <span>Runs use sample data.</span>
            </div>
            <h1>What should Nusa work on?</h1>
          </div>

          <form className="panel composer" onSubmit={startRun}>
            <label className="sr-only" htmlFor="task">Describe a task</label>
            <textarea
              id="task"
              ref={taskInput}
              placeholder="Describe a task…"
              value={task}
              rows={4}
              maxLength={4000}
              onChange={(event) => setTask(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && !event.nativeEvent.isComposing) {
                  event.preventDefault()
                  event.currentTarget.form?.requestSubmit()
                }
              }}
            />
            <div className="composer-actions">
              {selected && !running && <span className="follow-up">Follow up on this run</span>}
              <kbd className="shortcut">{navigator.platform.startsWith('Mac') ? '⌘' : 'Ctrl'} + Enter</kbd>
              <button className="primary-button" type="submit" disabled={running || !task.trim()}>
                Run task <span aria-hidden="true">↗</span>
              </button>
            </div>
          </form>

          <RunProgress run={selected} state={state} onStop={stopRun} />
          {selected && state && state.status !== 'running' && <RunResult key={selected.id} state={state} />}
        </main>
      </div>
    </div>
  )
}

const root = document.getElementById('root')
if (!root) throw new Error('Missing root element')

createRoot(root).render(<App />)
