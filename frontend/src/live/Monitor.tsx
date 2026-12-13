import { useEffect, useRef, useState } from 'react'
import type { Artifact, Event, Snapshot, TaskList } from './generated'
import { explain, Failure, frames, type API } from './transport'
import { Graph } from './Graph'

function Evidence({ api, id, artifact }: { api: API, id: string, artifact: string }) {
  const [data, setData] = useState<Artifact>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])
  async function load(download: boolean) {
    setBusy(true)
    setError('')
    const request = controller.current = new AbortController()
    try {
      const result = await api.artifact(id, artifact, request.signal)
      if (request.signal.aborted) return
      setData(result)
      if (!download) return
      const a = document.createElement('a')
      a.href = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' }))
      a.download = artifact + '.json'
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 1000)
    } catch (e) { setData(undefined); setError(explain(e)) }
    finally { setBusy(false) }
  }
  return <div className="stack">
    <code>{artifact}</code>
    <div className="row">
      <button disabled={busy} onClick={() => load(false)}>Inspect artifact</button>
      <button disabled={busy} className="outline-btn" onClick={() => load(true)}>Download JSON ↓</button>
    </div>
    {error && <p role="alert">{error}</p>}
    {data && <pre>{JSON.stringify(data,null,2)}</pre>}
  </div>
}

type Props = { id: string, api: API, project: string, owner: boolean, back: () => void }
export function Monitor({ id, api, project, owner, back }: Props) {
  const [snapshot, setSnapshot] = useState<Snapshot>()
  const [goal, setGoal] = useState('')
  const [tasks, setTasks] = useState<TaskList>([])
  const [events, setEvents] = useState<Event[]>([])
  const [connection, setConnection] = useState('Connecting')
  const [error, setError] = useState('')
  const [commandError, setCommandError] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, refresh] = useState(0)
  const cursor = useRef(0)

  useEffect(() => {
    const ctrl = new AbortController()
    const {signal} = ctrl
    let loadedGoal = false
    let retry = 0, version = 0, timer = 0, loading = false, dirty = false
    function reset() {
      cursor.current = 0
      loadedGoal = false
      version = 0
      setEvents([])
      setSnapshot(undefined)
      setTasks([])
      setGoal('')
    }
    function reject(e: unknown) {
      if (signal.aborted) return
      setError(explain(e))
      setConnection('Out of sync')
      if (e instanceof Failure && [401,403].includes(e.status)) {
        reset()
        ctrl.abort()
      }
    }
    // Coalesce audit bursts and refresh silent task changes without overlapping requests.
    async function sync() {
      if (signal.aborted) return
      if (loading) { dirty = true; return }
      loading = true
      try {
        const [run, list] = await Promise.all([api.getRun(id,signal), api.listTasks(id,signal)])
        if (signal.aborted) return
        if (run.project_id !== project || run.run_id !== id || list.some(x => x.task.run_id !== id))
          throw new Failure(403,'Unexpected run scope')
        if (run.state_version < version) return
        version = run.state_version
        setSnapshot(run)
        setTasks(list)
        setError('')
        if (owner && !loadedGoal) {
          const brief = await api.getCase(run.case_id,signal)
          if (!signal.aborted) { loadedGoal = true; setGoal(brief.goal) }
        }
      } catch (e) { reject(e) }
      finally {
        loading = false
        if (dirty) { dirty = false; void sync() }
      }
    }
    async function listen() {
      if (signal.aborted) return
      setConnection(cursor.current ? 'Reconnecting' : 'Connecting')
      try {
        const response = await api.events(id,String(cursor.current),signal)
        if (signal.aborted) return
        for await (const event of frames(response,id,project,cursor.current)) {
          if (signal.aborted) return
          setConnection('Connected')
          retry = 0
          if ('seq' in event) {
            cursor.current = event.seq
            setEvents(prev => [...prev,event])
          } else {
            version = Math.max(version,event.state_version)
          }
          void sync()
        }
      } catch (e) {
        if (signal.aborted) return
        if (e instanceof Failure && e.status === 409) reset()
        reject(e)
        retry = Math.min(5, retry + 1)
      }
      if (!signal.aborted) {
        setConnection('Reconnecting')
        timer = window.setTimeout(listen, 500 * 2 ** retry)
      }
    }
    void sync()
    void listen()
    const interval = window.setInterval(sync, 8000)
    return () => { ctrl.abort(); clearTimeout(timer); clearInterval(interval) }
  }, [api,id,project,owner,revision])

  async function cancel() {
    setBusy(true)
    setCommandError('')
    try { await api.cancel(id) }
    catch (e) { setCommandError(explain(e)) }
    finally { refresh(x => x + 1); setBusy(false) }
  }
  const run = snapshot
  return <div className="stack">
    <div className="row">
      <button onClick={back}>← Recent runs</button>
      <span role="status">{connection}</span>
      <button className="outline-btn" onClick={() => refresh(x => x+1)}>Refresh</button>
    </div>
    {error && <p role="alert">{error}</p>}
    {commandError && <p role="alert">{commandError}</p>}
    {!run && !error && <p>Loading run…</p>}
    {run && <>
      <section className="panel stack">
        <div className="row"><h2>{goal || run.case_id}</h2><span className="tag">{run.status}</span></div>
        <code>{run.run_id}</code>
        <div className="metrics">
          <div><small>Input tokens</small><b>{run.usage.input_tokens ?? '—'}</b></div>
          <div><small>Output tokens</small><b>{run.usage.output_tokens ?? '—'}</b></div>
          <div><small>Cost · USD</small><b>{run.usage.cost_usd ?? '—'}</b></div>
          <div><small>Request limit</small><b>{run.limits.max_requests}</b></div>
        </div>
        <p>Business limit {run.limits.business_cents} US cents · Configuration {run.config_version} · Version {run.state_version}</p>
        {run.benchmark && <p>Benchmark {run.benchmark.suite} · {run.benchmark.dataset_version}</p>}
        {run.approvals.length > 0 && <p>{run.approvals.length} pending approval(s)</p>}
        {owner && ['QUEUED','RUNNING','WAITING_APPROVAL','NEEDS_REVIEW'].includes(run.status) &&
          <button className="outline-btn danger" disabled={!!error || busy} onClick={cancel}>Cancel run</button>}
      </section>
      <section className="panel stack"><h2>Task graph</h2><Graph tasks={tasks} /></section>
      <section className="panel stack">
        <h2>Execution timeline</h2>
        {!events.length && <p>Waiting for audit events…</p>}
        {events.map(ev => <details className="audit" key={ev.event_id}>
          <summary>#{ev.seq} · {ev.kind} · {ev.status} {ev.agent_id && ' · ' + ev.agent_id}
            <time>{new Date(ev.recorded_at).toLocaleString()}</time></summary>
          <pre>{JSON.stringify(ev,null,2)}</pre>
        </details>)}
      </section>
      <section className="panel stack">
        <h2>Results &amp; evidence</h2>
        <p>{run.result?.summary || (run.status === 'FAILED' ? 'No public failure summary. Check the decision and outcome events.' : 'No public summary yet.')}</p>
        {events.filter(ev => ev.kind === 'receipt.recorded').map(ev =>
          <div key={ev.event_id}>Receipt · {ev.status}<code>{ev.receipt_ref}</code></div>)}
        {events.filter(ev => ev.actual).map(ev => <p key={ev.event_id}>Verification · {ev.actual?.status} · {ev.actual?.source}</p>)}
        {!run.artifacts.length && <p>No downloadable artifacts.</p>}
        {run.artifacts.map(a => <Evidence key={a} id={id} api={api} artifact={a} />)}
      </section>
    </>}
  </div>
}
