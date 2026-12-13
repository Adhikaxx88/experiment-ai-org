import { Live } from './live/Live'
import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import { createRun, getRunState, isEntryKey, isPreviewRunKey, outcomes, projectKnowledge, projects,
  readEntries, readPreviewRuns, savePreviewRun, withReportedTasks, type Outcome, type PreviewRun, type ProjectId } from './preview'
import { FixtureWorkspace } from './fixture-workspace'
import { KnowledgeBase } from './knowledge-base'
import { ProjectPicker } from './project-picker'
import { RunProgress } from './run-progress'
import { RunResult } from './run-result'
import { Bot } from './bot'
import favicon from './favicon.svg?raw'
import themeTokens from './theme.css?inline'
import './styles.css'
import './bot.css'

const themes = ['system', 'light', 'dark'] as const
type Theme = (typeof themes)[number]
// A favicon is a separate SVG document and cannot inherit the page's custom properties.
const iconWithTokens = favicon.replace('</svg>', '<style>' + themeTokens + '</style></svg>')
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
      <link rel="icon" type="image/svg+xml" href={'data:image/svg+xml,' + encodeURIComponent(
        iconWithTokens.replace('<svg ', '<svg data-theme="' + theme + '" '),
      )} />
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

function linkedRunId() {
  return location.hash.startsWith('#run/') ? location.hash.slice(5) : null
}

function linkedProject() {
  return projects.find(project => location.hash === '#knowledge/' + project.id)
}

function App() {
  const [narrow, setNarrow] = useState(() => matchMedia('(max-width: 720px)').matches)
  const [historyOpen, setHistoryOpen] = useState(!narrow)
  const drawerOpen = narrow && historyOpen
  const historyToggle = useRef<HTMLButtonElement>(null)
  const historyClose = useRef<HTMLButtonElement>(null)
  const [storedRuns, setRuns] = useState(readPreviewRuns)
  const [selectedId, setSelectedId] = useState<string | null>(() => linkedRunId() ?? storedRuns[0]?.id ?? null)
  const [view, setView] = useState<'task' | 'knowledge'>(() => linkedProject() ? 'knowledge' : 'task')
  const [draftProject, setDraftProject] = useState<ProjectId | null>(null)
  const [kbProject, setKbProject] = useState<ProjectId>(() => linkedProject()?.id ?? projects[0].id)
  const [entries, setEntries] = useState(readEntries)
  const [outcome, setOutcome] = useState<Outcome>('merged')
  const [task, setTask] = useState('')
  const [now, setNow] = useState(Date.now)
  const taskInput = useRef<HTMLTextAreaElement>(null)
  const runs = withReportedTasks(storedRuns, now)
  const selected = runs.find(({ id }) => id === selectedId) ?? null
  const parent = selected?.parentId ? runs.find(run => run.id === selected.parentId) : undefined
  const projectId = selected ? selected.projectId : draftProject
  const state = selected ? getRunState(selected, now) : null
  const running = state?.status === 'running'
  const nextUpdate = Math.min(...storedRuns.flatMap(run => {
    const current = getRunState(run, now)
    return current.status === 'running' ? [current.nextAt] : []
  }))

  useEffect(() => {
    const media = matchMedia('(max-width: 720px)')
    function resize() { setNarrow(media.matches); setHistoryOpen(!media.matches) }
    media.addEventListener('change', resize)
    return () => media.removeEventListener('change', resize)
  }, [])

  function closeDrawer() {
    setHistoryOpen(false)
    requestAnimationFrame(() => historyToggle.current?.focus())
  }

  useEffect(() => {
    if (!drawerOpen) return
    historyClose.current?.focus()
    function escape(event: KeyboardEvent) { if (event.key === 'Escape') closeDrawer() }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [drawerOpen])

  useEffect(() => {
    if (!Number.isFinite(nextUpdate)) return
    const timer = window.setTimeout(() => setNow(Date.now()), Math.max(0, nextUpdate - Date.now()) + 10)
    return () => window.clearTimeout(timer)
  }, [nextUpdate])

  useEffect(() => {
    function syncRuns(event: StorageEvent) {
      if (event.key === null || isEntryKey(event.key)) setEntries(readEntries())
      if (event.key === null || isPreviewRunKey(event.key)) {
        setRuns(readPreviewRuns())
        setNow(Date.now())
      }
    }
    window.addEventListener('storage', syncRuns)
    return () => window.removeEventListener('storage', syncRuns)
  }, [])

  useEffect(() => {
    function followLink() {
      const project = linkedProject()
      if (project) {
        setKbProject(project.id)
        setView('knowledge')
        return
      }
      setSelectedId(linkedRunId())
      setView('task')
      setTask('')
      setOutcome('merged')
      setNow(Date.now())
      if (matchMedia('(max-width: 720px)').matches) setHistoryOpen(false)
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', followLink)
    return () => window.removeEventListener('hashchange', followLink)
  }, [])

  function openKnowledge(id: ProjectId) {
    history.replaceState(null, '', '#knowledge/' + id)
    setKbProject(id)
    setView('knowledge')
    if (matchMedia('(max-width: 720px)').matches) setHistoryOpen(false)
  }

  function selectRun(run?: PreviewRun) {
    history.replaceState(null, '', run ? '#run/' + encodeURIComponent(run.id) : location.pathname + location.search)
    setView('task')
    setOutcome('merged')
    setDraftProject(null)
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

    const run = createRun(goal, projectId, outcome, selected?.sessionId)
    savePreviewRun(run)
    setRuns((previous) => [run, ...previous])
    selectRun(run)
  }

  function clarify(id: ProjectId) {
    if (!selected || selected.projectId) return
    const updated = { ...selected, projectId: id, startedAt: Date.now() }
    savePreviewRun(updated)
    setRuns(previous => previous.map(run => run.id === updated.id ? updated : run))
    setNow(updated.startedAt)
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
      <header className="topbar" inert={drawerOpen}>
        <a href="/" className="text-sm">Preview · Back to live</a>
        <div className="workspace-name">
          <button
            className="icon-button"
            ref={historyToggle}
            type="button"
            aria-label={historyOpen ? 'Hide history' : 'Show history'}
            aria-controls="history"
            aria-expanded={historyOpen}
            onClick={() => setHistoryOpen(!historyOpen)}
          >
            <span className="sidebar-icon" aria-hidden="true" />
          </button>
          <span className="brand"><Bot state="idle" size="sm" />Nusagent</span>
        </div>
        <ProjectPicker value={view === 'knowledge' ? kbProject : projectId}
          optional={view === 'task' && (!projectId || !selected)}
          disabled={view === 'task' && !!selected && state?.status !== 'clarifying'}
          onChange={id => {
            if (view === 'knowledge') { if (id) openKnowledge(id) }
            else if (state?.status === 'clarifying') { if (id) clarify(id) }
            else setDraftProject(id)
          }} />
        <ThemePicker />
      </header>

      {drawerOpen && <div className="scrim" aria-hidden="true" onClick={closeDrawer} />}
      <aside className="sidebar" id="history" aria-labelledby="history-title" hidden={!historyOpen}
        role={drawerOpen ? 'dialog' : undefined} aria-modal={drawerOpen || undefined}>
        <div className="sidebar-body">
          <div className="section-head"><h2 id="history-title">History</h2>
            {drawerOpen && <button ref={historyClose} className="icon-button" onClick={closeDrawer} aria-label="Close history">×</button>}
          </div>
          <button className="quiet-button new-session" type="button" onClick={() => selectRun()} disabled={running}>
            <span aria-hidden="true">+</span> New session
          </button>
          {runs.length === 0 ? <p className="empty-history">No runs yet.</p> : (
            <ul className="history-list">
              {runs.map((run) => (
                <li key={run.id}>
                  <button
                    type="button"
                    className="history-item"
                    aria-current={view === 'task' && run.id === selectedId ? 'true' : undefined}
                    disabled={running}
                    onClick={() => selectRun(run)}
                  >
                    <span className="history-task">{run.task}</span>
                    {run.parentId && <span className="parent-caption">Parent · {runs.find(item => item.id === run.parentId)?.task}</span>}
                    <time dateTime={new Date(run.startedAt).toISOString()}>{runDate.format(run.startedAt)}</time>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <BackendStatusLabel />
      </aside>

      <main className="main" inert={drawerOpen}>
        <div className="workspace-bar">
          <nav className="workspace-nav" aria-label="Workspace">
            <button aria-current={view === 'task' ? 'page' : undefined} onClick={() => {
              history.replaceState(null, '', selected ? '#run/' + encodeURIComponent(selected.id) : location.pathname + location.search)
              setView('task')
            }}>Task</button>
            <button aria-current={view === 'knowledge' ? 'page' : undefined}
              onClick={() => openKnowledge(view === 'task' && projectId ? projectId : kbProject)}>Knowledge base</button>
          </nav>
          <span className="preview-label"><span className="status-dot" />Preview</span>
        </div>
        {view === 'knowledge' ? <KnowledgeBase key={kbProject} projectId={kbProject}
          entries={projectKnowledge(kbProject, entries, runs, now)} onAdd={entry => setEntries(prev => [entry, ...prev])} /> : <>
          <div className="intro">
            <h1>What should Nusagent work on?</h1>
          </div>

          {selected && state?.status === 'clarifying' ? (
            <section className="panel question" aria-labelledby="clarify-title">
              <div className="bot-line"><div className="bot-stage"><Bot state="asking" size="lg" /></div>
                <div aria-live="polite"><p className="result-note">Orchestrator</p><h2 id="clarify-title">Which project is this for?</h2></div>
              </div>
              <p className="run-task">{selected.task}</p>
              <div className="project-options">{projects.map(project => (
                <button className="quiet-button" key={project.id} onClick={() => clarify(project.id)}>
                  {project.name}<span className="agent-meta">{project.repo}</span>
                </button>
              ))}</div>
            </section>
          ) : <form className="panel composer" onSubmit={startRun}>
            <textarea
              id="task"
              ref={taskInput}
              placeholder="Describe a task…"
              value={running ? selected?.task ?? '' : task}
              rows={4}
              readOnly={running}
              aria-label={running ? 'Current task' : 'Describe a task'}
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
              <label className="field">Preview outcome
                <select value={running ? selected?.outcome : outcome} disabled={running} onChange={e => setOutcome(outcomes.find(o => o.id === e.target.value)?.id ?? 'merged')}>
                  {outcomes.map(o => <option key={o.id} value={o.id}>{o.label}</option>)}
                </select>
              </label>
              {selected && !running && <span className="follow-up">Follow up on this run</span>}
              {!running && <kbd className="shortcut">{navigator.platform.startsWith('Mac') ? '⌘' : 'Ctrl'} + Enter</kbd>}
              {running ? <button className="quiet-button stop-button" type="button" onClick={stopRun}>
                <span className="stop-icon" aria-hidden="true" /> Stop run
              </button> : <button className="primary-button" type="submit" disabled={!task.trim()}>
                Run task <span aria-hidden="true">↗</span>
              </button>}
            </div>
          </form>}

          {state?.status !== 'clarifying' && <RunProgress run={selected} state={state} parent={parent} />}
          {selected && state && <RunResult key={selected.id} run={selected} state={state} />}
        </>}
      </main>
    </div>
  )
}

const root = document.getElementById('root')
if (!root) throw new Error('Missing root element')

const fixture = import.meta.env.DEV && new URLSearchParams(location.search).get('fixture')
createRoot(root).render(fixture === 't18' || fixture === 't19'
  ? <FixtureWorkspace mode={fixture} theme={<ThemePicker />} /> : location.pathname === "/preview" ? <App /> : <Live theme={<ThemePicker />} />)
