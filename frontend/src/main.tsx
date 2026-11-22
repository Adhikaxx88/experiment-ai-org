import { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'

type BackendStatus = 'checking' | 'connected' | 'unavailable'

const backendStatusText: Record<BackendStatus, string> = {
  checking: 'Mengecek koneksi',
  connected: 'Terhubung',
  unavailable: 'Tidak terhubung',
}

function App() {
  const [status, setStatus] = useState<BackendStatus>('checking')

  useEffect(() => {
    const controller = new AbortController()

    async function checkBackend() {
      const response = await fetch('/api/health', { signal: controller.signal })
      const body: unknown = response.ok ? await response.json() : null
      const connected =
        typeof body === 'object' && body !== null && 'status' in body && body.status === 'ok'
      setStatus(connected ? 'connected' : 'unavailable')
    }

    void checkBackend().catch(() => {
      if (!controller.signal.aborted) setStatus('unavailable')
    })

    return () => controller.abort()
  }, [])

  return (
    <main className="mx-auto max-w-xl px-6 py-20">
      <h1 className="text-4xl font-semibold tracking-tight">Nusa</h1>
      <p className="mt-6 border-t border-slate-200 pt-4 text-slate-700" role="status">
        Backend: {backendStatusText[status]}
      </p>
    </main>
  )
}

const root = document.getElementById('root')
if (!root) throw new Error('Missing root element')

createRoot(root).render(<App />)
