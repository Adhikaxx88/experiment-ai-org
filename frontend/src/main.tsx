import { useEffect, useLayoutEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'

const themes = ['system', 'light', 'dark'] as const
type Theme = (typeof themes)[number]
type BackendStatus = 'checking' | 'connected' | 'unavailable'

const backendLabels: Record<BackendStatus, string> = {
  checking: 'Checking backend',
  connected: 'Backend connected',
  unavailable: 'Backend offline',
}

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

  return (
    <div className="app" data-history-open={historyOpen}>
      <aside className="sidebar" id="history" aria-labelledby="history-title" hidden={!historyOpen}>
        <div className="brand">
          <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>
          Nusa
        </div>
        <div className="sidebar-body">
          <h2 id="history-title">History</h2>
          <p className="empty-history">No runs yet.</p>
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

          <form className="panel composer">
            <label className="sr-only" htmlFor="task">Describe a task</label>
            <textarea id="task" placeholder="Describe a task…" rows={4} />
            <div className="composer-actions">
              <button className="primary-button" type="submit" disabled>
                Run task <span aria-hidden="true">↗</span>
              </button>
            </div>
          </form>

          <section className="activity" aria-labelledby="progress-title">
            <h2 id="progress-title">Progress</h2>
            <div className="panel progress-panel">
              <div className="progress-art"><span className="status-dot" aria-hidden="true" /></div>
              <p className="progress-label">Waiting for a task</p>
            </div>
          </section>
        </main>
      </div>
    </div>
  )
}

const root = document.getElementById('root')
if (!root) throw new Error('Missing root element')

createRoot(root).render(<App />)
