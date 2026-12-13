import { client } from './generated'
import type { Approval, Event, Run } from './generated'

export type Transport = <T>(method: string, path: string, fields: Record<string, string | undefined>,
  body: unknown, signal?: AbortSignal, stream?: boolean) => Promise<T>
export type API = ReturnType<typeof client>
export class Failure extends Error {
  constructor(public status: number, message: string) { super(message) }
}
export const explain = (e: unknown) => e instanceof Failure ? e.message : 'Connection lost. Check the API and try again.'

export function connect(token: string, expired: () => void) {
  let retryAt = 0
  const send: Transport = async <T,>(method: string, path: string, fields: Record<string, string | undefined>,
    body: unknown, signal?: AbortSignal, stream?: boolean): Promise<T> => {
    if (Date.now() < retryAt) throw new Failure(429, 'Rate limit reached. Please wait a minute.')
    const headers = new Headers({ Authorization: 'Bearer ' + token })
    for (const [name, value] of Object.entries(fields)) if (value !== undefined) headers.set(name, value)
    if (body !== undefined) headers.set('Content-Type', 'application/json')
    const res = await fetch(path, { method, headers, body: JSON.stringify(body), signal,
      cache: 'no-store', mode: 'same-origin', redirect: 'error', credentials: 'omit' })
    if (!res.ok) {
      if (res.status === 401) expired()
      if (res.status === 429) retryAt = Date.now() + Number(res.headers.get('Retry-After') || 60) * 1000
      const reasons: Record<number, string> = {
        400: 'Check the fields and reference IDs.', 401: 'Invalid grant or expired session.',
        403: 'Access denied for this account.', 409: 'State changed. Refresh before retrying.',
        429: 'Rate limit reached. Please wait a minute.', 503: 'Service unavailable. Check the API and evidence store.',
      }
      const info = await res.json().catch(() => null)
      const trace = info?.error?.trace_id
      throw new Failure(res.status, (reasons[res.status] || 'Request failed') + (trace ? ' · Trace ' + trace : ''))
    }
    if (stream) {
      if (!res.headers.get('Content-Type')?.startsWith('text/event-stream')) throw new Failure(502, 'Invalid event stream')
      return res as T
    }
    if (res.status === 204) return undefined as T
    const data = await res.json()
    if (data?.binding_hash && res.headers.get('ETag') !== binding(data)) throw new Failure(409, 'Approval binding mismatch')
    return data
  }
  return client(send)
}

export const binding = (a: Approval) => '"' + a.binding_hash + '"'

// T04 sends one JSON line per frame. Only persisted audit frames advance the cursor.
export async function* frames(response: Response, run: string, project: string, cursor: number) {
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) return
      buffer += value
      const parts = buffer.split(/\r?\n\r?\n/)
      buffer = parts.pop()!
      for (const part of parts) {
        const lines = part.split(/\r?\n/)
        const field = (name: string) => lines.find(line => line.startsWith(name + ':'))?.slice(name.length + 1).trim()
        const raw = field('data')
        if (!raw) continue
        const msg: Run | Event = JSON.parse(raw)
        if (msg.run_id !== run || msg.project_id !== project) throw new Failure(403, 'Stream scope mismatch')
        if ('seq' in msg) {
          if (field('id') !== String(msg.seq) || msg.seq !== ++cursor || field('event') !== msg.kind)
            throw new Failure(409, 'Audit cursor mismatch')
        } else if (field('event') !== 'run.status' || !msg.state_version) throw new Failure(409, 'Invalid snapshot')
        yield msg
      }
    }
  } finally { await reader.cancel().catch(() => {}) }
}
