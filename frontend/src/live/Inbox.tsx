import { useEffect, useRef, useState } from 'react'
import type { Approval, Pending, Resolution } from './generated'
import { binding, explain, type API } from './transport'

export function Payload({ approval }: { approval: Approval }) {
  return <div className="stack">
    <h2>Exact action payload</h2>
    <pre>{JSON.stringify(approval.request,null,2)}</pre>
    <p>Policy {approval.policy_version} · Expires {new Date(approval.expires_at).toLocaleString()}</p>
    <code>{approval.binding_hash}</code>
  </div>
}

export function Inbox({ api }: { api: API }) {
  const [items, setItems] = useState<Pending>()
  const [review, setReview] = useState<Approval>()
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const guard = useRef(false)
  const [revision, refresh] = useState(0)
  useEffect(() => {
    const ctrl = new AbortController()
    setItems(undefined)
    setReview(undefined)
    api.pending(ctrl.signal).then(setItems).catch(e => { if (!ctrl.signal.aborted) setError(explain(e)) })
    return () => ctrl.abort()
  }, [api,revision])
  useEffect(() => {
    if (!review) return
    const timer = setTimeout(() => {
      setReview(undefined)
      setError('This approval expired. Refresh the inbox.')
    }, Math.max(0,Date.parse(review.expires_at)-Date.now()))
    return () => clearTimeout(timer)
  }, [review])

  async function request(item: Pending[number] | Approval, decision?: Resolution['decision']) {
    if (guard.current) return
    guard.current = true
    setBusy(true)
    setError('')
    setMessage('')
    setReview(undefined)
    try {
      if ('request' in item && decision) {
        const result = await api.resolve(item.request.run_id,item.action_id,binding(item),{decision})
        setMessage(result.decision)
        refresh(x => x+1)
      } else if ('run_id' in item) {
        const data = await api.approval(item.run_id,item.action_id)
        if (data.request.run_id !== item.run_id || data.action_id !== item.action_id) throw new Error()
        setReview(data)
      }
    } catch (e) { setError(explain(e)) }
    finally { guard.current = false; setBusy(false) }
  }
  return <div className="stack">
    <section className="panel stack">
      <div className="row"><h2>Assigned to you</h2>
        <button disabled={busy} onClick={() => { setError(''); refresh(x => x+1) }}>Refresh</button></div>
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      {(!items || busy) && !error && <p>Loading…</p>}
      {items?.length === 0 && <p>No pending approvals.</p>}
      {items?.map(item => <button className="row item" key={item.action_id} onClick={() => request(item)} disabled={busy}>
        <span>Expires {new Date(item.expires_at).toLocaleString()}<code>{item.action_id}</code></span>
        Review →
      </button>)}
    </section>
    {review && <section className="panel stack">
      <Payload approval={review} />
      <div className="row">
        <button className="outline-btn danger" onClick={() => request(review,'DENIED')}>Deny</button>
        <button className="solid" onClick={() => request(review,'APPROVED')}>Approve</button>
      </div>
    </section>}
  </div>
}
