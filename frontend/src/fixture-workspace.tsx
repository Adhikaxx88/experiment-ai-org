import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'

type Project = 'A' | 'B'
export type FixtureMode = 't18' | 't19'
const baseOutcomes = [{ id: 'pass', label: 'Pass' }, { id: 'manual', label: 'Manual stop' }]
const outcomes = {
  t18: [...baseOutcomes.slice(0, 1), { id: 'fail', label: 'Fail' }, baseOutcomes[1]],
  t19: [...baseOutcomes, { id: 'budget', label: 'Budget stop' },
    { id: 'model-limit', label: 'Model limit' }, { id: 'tool-limit', label: 'Tool limit' },
    { id: 'combined-fail', label: 'Combined test failure' }, { id: 'invalid-plan', label: 'Invalid plan' }],
}
type RuntimeRun = Run & {
  stop_reason: 'budget' | 'limit' | 'user' | null
  stop_ready: boolean
  model_limit: number
  tool_limit: number
  model_calls: number
  tool_calls: number
  total_spend: string
}
type Status = 'running' | 'passed' | 'failed' | 'stopped'
type Entry = { id: string; body: string; run_id: string | null }
type QueueItem = { id: string; branch: string; commit: string }
type Run = QueueItem & {
  task: string; status: Status; summary: string; cost_usd: string; queued: boolean; retained: boolean
}
type View = { entries: Entry[]; runs: Run[]; queue: QueueItem[] }

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isEntry(value: unknown): value is Entry {
  return object(value) && typeof value.id === 'string' && typeof value.body === 'string'
    && (value.run_id === null || typeof value.run_id === 'string')
}

function isQueueItem(value: unknown): value is QueueItem {
  return object(value) && typeof value.id === 'string' && typeof value.branch === 'string'
    && typeof value.commit === 'string'
}

function isRun(value: unknown): value is Run {
  return object(value) && typeof value.task === 'string'
    && (value.status === 'running' || value.status === 'passed' || value.status === 'failed'
      || value.status === 'stopped') && typeof value.summary === 'string'
    && typeof value.cost_usd === 'string' && typeof value.queued === 'boolean'
    && typeof value.retained === 'boolean' && isQueueItem(value)
}

function readView(value: unknown): View {
  if (!object(value) || !Array.isArray(value.entries) || !value.entries.every(isEntry)
    || !Array.isArray(value.runs) || !value.runs.every(isRun)
    || !Array.isArray(value.queue) || !value.queue.every(isQueueItem)) {
    throw new Error('Invalid fixture response.')
  }
  return { entries: value.entries, runs: value.runs, queue: value.queue }
}

function isRuntimeRun(value: unknown): value is RuntimeRun {
  return object(value) && 'stop_reason' in value
    && (value.stop_reason === null || value.stop_reason === 'budget' || value.stop_reason === 'limit'
      || value.stop_reason === 'user')
    && typeof value.stop_ready === 'boolean' && typeof value.total_spend === 'string'
    && typeof value.model_limit === 'number' && typeof value.tool_limit === 'number'
    && typeof value.model_calls === 'number' && typeof value.tool_calls === 'number' && isRun(value)
}

async function request(mode: FixtureMode, project: Project, path: string, data?: Record<string, string>): Promise<unknown> {
  const response = await fetch('/api/' + mode + '/' + project + path, data && {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
  })
  const body: unknown = await response.json()
  if (!response.ok) {
    throw new Error(object(body) && typeof body.error === 'string' ? body.error : 'Fixture request failed.')
  }
  return body
}

export function FixtureWorkspace({ mode, theme }: { mode: FixtureMode; theme: ReactNode }) {
  const [project, setProject] = useState<Project | null>(null)
  const [draft, setDraft] = useState('')
  const [needsProject, setNeedsProject] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const picker = useRef<HTMLSelectElement>(null)

  async function selectProject(id: string) {
    if (id !== 'A' && id !== 'B') {
      setProject(null)
      return
    }
    if (needsProject) {
      setSubmitting(true)
      setError('')
      try {
        await request(mode, id, '/runs', { task: draft, outcome: 'pass' })
        setDraft('')
        setNeedsProject(false)
      } catch (failure) {
        setError(failure instanceof Error ? failure.message : 'Fixture submission failed.')
        return
      } finally {
        setSubmitting(false)
      }
    }
    setProject(id)
  }

  return (
    <div className="app fixture-workspace" data-history-open={false}>
      <header className="topbar">
        <span className="brand">Nusagent</span>
        <label className="field project-field">Project
          <select ref={picker} value={project ?? ''} disabled={submitting}
            onChange={event => void selectProject(event.target.value)}>
            <option value="">Select a project</option>
            <option value="A">Project A</option>
            <option value="B">Project B</option>
          </select>
        </label>
        {theme}
      </header>
      <main className="main">
        {project ? <ProjectWorkspace key={project} project={project} mode={mode} initialTask={draft} /> : (
          <>
            <div className="intro"><h1>What should Nusagent work on?</h1></div>
            <form className="panel composer" onSubmit={event => {
              event.preventDefault()
              if (!draft.trim() || needsProject) return
              setNeedsProject(true)
              picker.current?.focus()
            }}>
              <textarea aria-label="Describe a task" placeholder="Describe a task" value={draft}
                rows={4} maxLength={4000} readOnly={needsProject}
                onChange={event => setDraft(event.target.value)} />
              <div className="composer-actions">
                {needsProject ? <p className="fixture-prompt" role="status">Which project is this for? Select an existing project to run the task.</p>
                  : <button className="primary-button" disabled={!draft.trim()}>Run task</button>}
              </div>
              {error && <p className="run-error" role="alert">{error}</p>}
            </form>
          </>
        )}
      </main>
    </div>
  )
}

function ProjectWorkspace({ project, initialTask, mode }: {
  project: Project; initialTask: string; mode: FixtureMode
}) {
  const [view, setView] = useState<View>()
  const [task, setTask] = useState(initialTask)
  const [outcome, setOutcome] = useState('pass')
  const [document, setDocument] = useState('')
  const [editId, setEditId] = useState<string>()
  const [query, setQuery] = useState('')
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const [section, setSection] = useState<'task' | 'knowledge'>('task')
  const running = view?.runs.find(run => run.status === 'running')
  const stopping = running && isRuntimeRun(running) && !!running.stop_reason

  useEffect(() => {
    let current = true
    void request(mode, project, mode === 't19' ? '?runs=1' : '').then(readView).then(initial => {
      if (current) setView(initial)
    }).catch(() => {
      if (current) setError('Could not load the fixture project.')
    }).finally(() => {
      if (current) setBusy(false)
    })
    return () => { current = false }
  }, [mode, project])

  useEffect(() => {
    if (mode !== 't19' || section !== 'task' || !running || busy) return
    let current = true
    const timer = window.setTimeout(() => {
      void request(mode, project, '?runs=1').then(readView).then(next => {
        if (current) setView(next)
      }).catch(failure => {
        if (current) setError(failure instanceof Error ? failure.message : 'Fixture polling failed.')
      })
    }, 700)
    return () => { current = false; window.clearTimeout(timer) }
  }, [mode, project, section, running, busy])

  async function refresh(search = '', target = section) {
    const path = mode === 't19' && target === 'task' ? '?runs=1' : '?q=' + encodeURIComponent(search)
    setView(readView(await request(mode, project, path)))
  }

  async function perform(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    try { await action() }
    catch (failure) { setError(failure instanceof Error ? failure.message : 'Fixture request failed.') }
    finally { setBusy(false) }
  }

  function begin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void perform(async () => {
      await request(mode, project, '/runs', { task, outcome })
      setTask('')
      await refresh()
    })
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void perform(async () => {
      await request(mode, project, editId ? '/documents/' + encodeURIComponent(editId) : '/documents',
        { text: document })
      setEditId(undefined)
      setDocument('')
      setQuery('')
      await refresh()
    })
  }

  function navigate(next: 'task' | 'knowledge') {
    setSection(next)
    setQuery('')
    void perform(() => refresh('', next))
  }

  return (
    <>
      <div className="workspace-bar">
        <nav className="workspace-nav" aria-label="Workspace">
          <button type="button" disabled={busy} aria-current={section === 'task' ? 'page' : undefined}
            onClick={() => navigate('task')}>Task</button>
          <button type="button" disabled={busy} aria-current={section === 'knowledge' ? 'page' : undefined}
            onClick={() => navigate('knowledge')}>Knowledge base</button>
        </nav>
      </div>
      {error && <p className="run-error" role="alert">{error}</p>}
      {section === 'task' ? <>
        <div className="intro"><h1>What should Nusagent work on?</h1></div>
        <form className="panel composer" onSubmit={begin}>
          <textarea aria-label="Describe a task" placeholder="Describe a task" value={task}
            rows={4} maxLength={4000} disabled={busy || !!running} onChange={event => setTask(event.target.value)} />
          <div className="composer-actions">
            <label className="field">Fixture outcome
              <select value={outcome} disabled={busy || !!running} onChange={event => {
                const selected = outcomes[mode].find(item => item.id === event.target.value)
                if (selected) setOutcome(selected.id)
              }}>
                {outcomes[mode].map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
              </select>
            </label>
            {running ? <button className="quiet-button stop-button" type="button"
              disabled={busy || (isRuntimeRun(running) && (!running.stop_ready || !!running.stop_reason))}
              onClick={() => void perform(async () => {
                await request(mode, project, '/stop', { id: running.id })
                await refresh()
              })}><span className="stop-icon" aria-hidden="true" />{stopping ? 'Stopping?' : 'Stop run'}</button> : (
              <button className="primary-button" disabled={busy || !task.trim()}>Run task</button>
            )}
          </div>
        </form>
        <section className="activity fixture-results" aria-label="Run results">
          {view?.runs.slice().reverse().map(run => (
            <article className="panel entry fixture-result" key={run.id}>
              <header className="fixture-result-head">
                <div>
                  <p className="badge" data-status={run.status === 'passed' ? 'completed' : run.status}>{run.status}{isRuntimeRun(run) && run.stop_reason ? ', ' + run.stop_reason : ''}</p>
                  <h2>{run.task}</h2>
                </div>
                <dl className="fixture-cost"><dt>Synthetic cost</dt><dd>USD {run.cost_usd}</dd></dl>
              </header>
              <p role="status">{run.summary}</p>
              <dl className="destinations">
                {isRuntimeRun(run) && <>
                  <div><dt>Total synthetic spend</dt><dd>USD {run.total_spend}</dd></div>
                  <div><dt>Model calls</dt><dd>{run.model_calls} / {run.model_limit}</dd></div>
                  <div><dt>Tool calls</dt><dd>{run.tool_calls} / {run.tool_limit}</dd></div>
                </>}
                <div><dt>Merge queue</dt><dd data-status={run.queued ? 'Queued' : undefined}>{run.queued ? 'Queued' : 'Not queued'}</dd></div>
                <div><dt>Work retained</dt><dd>{run.retained ? 'Yes' : 'No'}</dd></div>
              </dl>
              {run.branch && <code>{run.branch}</code>}
            </article>
          ))}
        </section>
        <section className="activity" aria-label="Fixture merge queue">
          <h2>Fixture merge queue</h2>
          {view?.queue.length ? <ul className="entry-list">{view.queue.map(item => (
            <li className="panel entry" key={item.id}><code>{item.branch}</code></li>
          ))}</ul> : <p>No branches queued.</p>}
        </section>
      </> : <>
        <div className="intro"><h1>Knowledge base</h1></div>
        <form className="panel composer" onSubmit={save}>
          <textarea aria-label="Document content" placeholder="Write a project document" value={document} rows={4}
            maxLength={4000} disabled={busy} onChange={event => setDocument(event.target.value)} />
          <div className="composer-actions">
            {editId && <button className="quiet-button" type="button" disabled={busy}
              onClick={() => { setEditId(undefined); setDocument('') }}>Cancel edit</button>}
            <button className="primary-button" disabled={busy || !document.trim()}>
              {editId ? 'Save edit' : 'Add document'}
            </button>
          </div>
        </form>
        <section className="activity" aria-label="Knowledge entries">
          <form className="section-head fixture-search" onSubmit={event => {
            event.preventDefault()
            void perform(() => refresh(query))
          }}>
            <input type="search" aria-label="Search entries" value={query}
              placeholder="Search entries" onChange={event => setQuery(event.target.value)} />
            <button className="quiet-button" disabled={busy}>Search</button>
          </form>
          {view?.entries.length ? <ul className="entry-list">{view.entries.map(entry => (
            <li className="panel entry" key={entry.id}>
              <p>{entry.body}</p>
              {entry.run_id ? <small>Source run <code>{entry.run_id}</code></small> : (
                <button className="quiet-button" type="button" disabled={busy}
                  onClick={() => { setEditId(entry.id); setDocument(entry.body) }}>Edit document</button>
              )}
            </li>
          ))}</ul> : <p>No matching entries.</p>}
        </section>
      </>}
    </>
  )
}
