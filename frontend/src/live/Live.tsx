import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Bot } from '../bot'
import { connect, explain, Failure, type API } from './transport'
import type { Project, RecentRuns, Session } from './generated'
import { Intake } from './Intake'
import { Monitor } from './Monitor'
import { Inbox } from './Inbox'
import './live.css'

type Account = Omit<Session, 'token'>
type Connection = { user: Account, api: API }
const sections = ['New run', 'Run monitor', 'Approvals', 'Knowledge Base', 'Governance', 'Configuration', 'Benchmark']
const uuid = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/
const home = (user: Account) => ({owner: 0, auditor: 1, approver: 2, admin: 5, worker: 5})[user.role]
export function allowed(user: Account, index: number) {
  if (index === 0) return user.role === 'owner'
  if (index === 1) return user.role === 'owner' || user.role === 'auditor'
  if (index === 2) return user.role === 'approver'
  return index >= 3 && index < sections.length && user.role !== 'worker'
}

export function Live({ theme }: { theme: ReactNode }) {
  const [active, setActive] = useState<Connection>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    if (!active) return
    const timeout = window.setTimeout(() => {
      setActive(undefined)
      setError('Session expired. Sign in again.')
    }, Math.max(0, Date.parse(active.user.expires_at) - Date.now()))
    return () => clearTimeout(timeout)
  }, [active])

  async function signIn(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const input = e.currentTarget.elements.namedItem('grant') as HTMLInputElement
    const login = connect(input.value.trim(), () => {})
    input.value = ''
    setBusy(true)
    setError('')
    try {
      const { token, ...user } = await login.login()
      const api: API = connect(token, () => {
        setActive(prev => prev?.api === api ? undefined : prev)
        setError('Session expired. Sign in again.')
      })
      if (user.role === 'worker') {
        await api.logout()
        setError('This workspace requires a human account.')
      } else setActive({ api, user })
    } catch (err) { setError(explain(err)) }
    finally { setBusy(false) }
  }

  return <div className="live">
    <header className="mast">
      <div className="brand"><Bot state="idle" size="sm" /> Nusa</div>
      <span className="edition">Workspace</span>
      {theme}
      {active && <button className="outline-btn" onClick={() => {
        location.hash = ''
        setActive(undefined)
        void active.api.logout().catch(() => setError('Signed out locally. Server logout could not be confirmed.'))
      }}>Sign out</button>}
    </header>
    {active ? <Workspace {...active} /> :
      <main className="entry">
        <div className="entry-art" aria-hidden="true"><div><Bot state="idle" size="lg" /></div></div>
        <form onSubmit={signIn} className="stack">
          <small>Local access</small><h1>Open your workspace</h1>
          <p>Use your project grant to manage runs, review decisions and inspect evidence.</p>
          <label>Access grant<input name="grant" type="password" required autoComplete="off" pattern="[a-f0-9]{64}" placeholder="64-character local grant" /></label>
          {error && <p role="alert">{error}</p>}
          <button className="solid" disabled={busy}>{busy ? 'Connecting…' : 'Sign in →'}</button>
          <a href="/preview">Explore Preview · local demo ↗</a>
        </form>
      </main>}
  </div>
}

function Workspace({ user, api }: Connection) {
  const readID = () => uuid.test(location.hash.slice(1)) && allowed(user, 1) ? location.hash.slice(1) : ''
  const [id, setID] = useState(readID)
  const [page, setPage] = useState(id ? 1 : home(user))
  const [project, setProject] = useState<Project>()
  const [setup, setSetup] = useState(false)
  const [creating, setCreating] = useState(false)
  const [recent, setRecent] = useState<RecentRuns>()
  const [error, setError] = useState('')
  const [revision, refresh] = useState(0)
  useEffect(() => {
    const change = () => {
      const key = readID()
      setID(key)
      if (key) setPage(1)
    }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [user])
  useEffect(() => {
    const controller = new AbortController()
    const {signal} = controller
    const fail = (e: unknown) => { if (!signal.aborted) setError(explain(e)) }
    setError('')
    if (user.role === 'owner' || user.role === 'admin') api.getProject(signal).then(data => {
      if (!signal.aborted) { setProject(data); setSetup(false) }
    }).catch(e => {
      if (!signal.aborted && user.role === 'admin' && e instanceof Failure && e.status === 403) setSetup(true)
      else fail(e)
    })
    if (page === 1 && !id) {
      setRecent(undefined)
      api.recentRuns(signal).then(list => { if (!signal.aborted) setRecent(list) }).catch(fail)
    }
    return () => controller.abort()
  }, [page, id, api, revision, user])

  async function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const name = String(new FormData(e.currentTarget).get('project')).trim()
    setCreating(true)
    setError('')
    try {
      setProject(await api.createProject({ name }))
      setSetup(false)
    } catch (err) { setError(explain(err)) }
    finally { setCreating(false) }
  }

  function go(index: number, run = '') {
    if (!allowed(user, index)) return
    if (run) location.hash = run
    else history.replaceState(null, '', location.pathname)
    setPage(index)
    setID(run)
    refresh(x => x + 1)
  }

  return <div className="shell">
    <aside>
      <small>Project</small><b title={user.project}>{project?.name || user.project}</b>
      <nav>{sections.map((title, i) => allowed(user, i) &&
        <button key={title} aria-current={page === i ? 'page' : undefined} onClick={() => go(i)}>
          <span aria-hidden="true">{['＋','◎','✓','▤','◇','⚙','◫'][i]}</span>{title}
        </button>)}</nav>
      <div className="identity"><b>{user.actor}</b><p>{user.role}</p></div>
    </aside>
    <main>
      <div className="row"><small>Workspace / {user.role}</small><span className="tag">Live API</span></div>
      <h1>{sections[page]}</h1>
      {error && <p role="alert">{error} <button onClick={() => refresh(x => x + 1)}>Retry</button></p>}
      {page === 0 && <Intake api={api} user={user} open={run => go(1, run)} />}
      {page === 1 && (id ?
        <Monitor key={id} id={id} api={api} project={user.project} owner={user.role === 'owner'} back={() => go(1)} /> :
        <section className="panel stack">
          <div className="row"><h2>Recent runs</h2><button onClick={() => refresh(x => x + 1)}>Refresh</button></div>
          <form className="row" onSubmit={e => {
            e.preventDefault()
            go(1, String(new FormData(e.currentTarget).get('id')))
          }}>
            <input aria-label="Run ID" name="id" placeholder="Enter a run UUID" required pattern={uuid.source}/>
            <button className="outline-btn">Open</button>
          </form>
          {!recent && !error && <p>Loading…</p>}
          {recent?.length === 0 && <p>No accessible runs yet.</p>}
          {recent?.map(r => <button key={r.run_id} className="row item" onClick={() => go(1,r.run_id)}>
            <span>{r.case_id}<code>{r.run_id}</code></span><span className="tag">{r.status}</span>
          </button>)}
        </section>)}
      {page === 2 && <Inbox api={api} />}
      {page === 5 && setup && user.role === 'admin' && <form className="panel stack mb-4" onSubmit={create}>
        <h2>Initialize project</h2>
        <p>Create the project assigned to this grant so owners can submit cases.</p>
        <label>Project name<input required name="project" maxLength={128} placeholder="procurement" /></label>
        <button className="solid" disabled={creating}>Create project</button>
      </form>}
      {page >= 3 && <section className="panel stack">
        <h2>{['Knowledge indexing','Policy registry','Provider settings','Benchmark runner'][page-3]}</h2>
        <p>Belum tersedia · This feature is not available in this workspace yet.</p>
        {page === 5 && <><b>Project ID</b><code>{user.project}</code><b>Session expires</b><p>{new Date(user.expires_at).toLocaleString()}</p></>}
        {page === 6 && allowed(user,1) && <button onClick={() => go(1)}>Inspect recorded benchmark details in Run monitor →</button>}
      </section>}
    </main>
  </div>
}
