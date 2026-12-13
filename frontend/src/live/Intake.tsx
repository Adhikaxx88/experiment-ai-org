import { useRef, useState, type FormEvent } from 'react'
import type { Case, Session, Risk } from './generated'
import { explain, type API } from './transport'

const key = /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$/
export function Intake({ api, user, open }: {
  api: API, user: Omit<Session, 'token'>, open: (id: string) => void
}) {
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const last = useRef({payload: '', id: ''})
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (pending) return
    const data = new FormData(e.currentTarget)
    const text = (k: string) => String(data.get(k)).trim()
    const refs = (k: string) => text(k).split(',').map(x => x.trim()).filter(Boolean)
    const resources = refs('resources'), files = refs('files'), evidence = refs('evidence')
    if (!text('goal') || !text('criteria') || !resources.length || !evidence.length ||
        [resources,files,evidence].some(list => list.length > 128 || list.some(k => !key.test(k))) || !key.test(text('domain'))) {
      setError('Enter a goal, success criteria and valid IDs. Use comma-separated references without spaces.')
      return
    }
    const fields = {
      goal: text('goal'), owner: user.actor, domain: text('domain'), risk: text('risk') as Risk,
      scope: { project: user.project, resources }, input_refs: files, evidence,
      success_criteria: [text('criteria')],
      limits: { business_cents: Number(text('limit')), max_requests: Number(text('quota')) },
    }
    const payload = JSON.stringify(fields)
    if (last.current.payload !== payload) last.current = {payload, id: crypto.randomUUID()}
    const body: Case = {schema_version: '1.0', case_id: last.current.id, ...fields}
    setError('')
    setPending(true)
    try { open((await api.createRun(body.case_id, body)).run_id) }
    catch (err) { setError(explain(err)) }
    finally { setPending(false) }
  }
  return <form onSubmit={submit}>
    <fieldset className="stack" disabled={pending}>
      <section className="panel stack">
        <div className="row"><h2>Case brief</h2><small>01 / 02</small></div>
        <label>Project<input readOnly value={user.project} /></label>
        <label>Goal<textarea name="goal" required maxLength={4096} placeholder="What should this run accomplish?" /></label>
        <div className="pair">
          <label>Domain pack<input name="domain" required placeholder="customer_ops" /></label>
          <label>Risk<select name="risk">{['routine','exploratory','consequential','strategic'].map(r => <option key={r}>{r}</option>)}</select></label>
          <label>Resource IDs<input name="resources" required placeholder="store-a, catalog" /></label>
          <label>File references (optional)<input name="files" placeholder="quote-7, brief-1" /></label>
        </div>
        <p>Use registered IDs only. Keep credentials and private file contents out of the brief.</p>
        <label>Success criteria<input name="criteria" maxLength={4096} required placeholder="What should be verified?" /></label>
        <label>Evidence IDs<input name="evidence" required defaultValue="receipt, read_back" /></label>
      </section>
      <section className="panel stack">
        <div className="row"><h2>Run limits</h2><small>02 / 02</small></div>
        <div className="pair">
          <label>Business limit (USD cents)<input type="number" name="limit" min="0" max={Number.MAX_SAFE_INTEGER} required defaultValue="0" /></label>
          <label>AI request quota<input type="number" name="quota" min="1" max="1000000" required defaultValue="10" /></label>
        </div>
      </section>
      {error && <p role="alert">{error}</p>}
      <div className="row"><p>Submitting queues a case. Agent execution is not connected yet.</p>
        <button className="solid">{pending ? 'Submitting…' : 'Submit case →'}</button></div>
    </fieldset>
  </form>
}
