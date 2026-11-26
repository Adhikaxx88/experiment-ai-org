import { useRef, useState, type FormEvent } from 'react'
import { projects, saveEntry, type KnowledgeEntry, type ProjectId } from './preview'
import { Bot, type BotState } from './bot'

export function KnowledgeBase({ projectId, entries, onAdd }: {
  projectId: ProjectId
  entries: KnowledgeEntry[]
  onAdd: (entry: KnowledgeEntry) => void
}) {
  const [query, setQuery] = useState('')
  const [note, setNote] = useState('')
  const [feedback, setFeedback] = useState<{ state: BotState; text: string } | null>(null)
  const upload = useRef<HTMLInputElement>(null)
  const filtered = entries.filter(entry =>
    [entry.title, entry.content, entry.source, entry.status, entry.runId].join(' ').toLowerCase().includes(query.trim().toLowerCase()))
  const project = projects.find(p => p.id === projectId)
  function add(source: 'Document' | 'User input', title: string, content: string) {
    try {
      onAdd(saveEntry(projectId, source, title, content))
      setFeedback({ state: 'done', text: 'Added to ' + project?.name + '.' })
      return true
    } catch {
      setFeedback({ state: 'error', text: 'Could not save this entry in browser storage.' })
      return false
    }
  }
  function addNote(event: FormEvent) {
    event.preventDefault()
    const content = note.trim()
    if (content && add('User input', content.split('\n')[0], content)) setNote('')
  }
  async function addDocument(file: File) {
    if (!/\.(txt|md)$/i.test(file.name)) {
      setFeedback({ state: 'error', text: 'Choose a plain text or Markdown file.' })
      return
    }
    try {
      setFeedback({ state: 'planning', text: 'Reading document…' })
      const content = await file.text()
      if (!content.trim()) { setFeedback({ state: 'error', text: 'The document is empty.' }); return }
      add('Document', file.name, content)
    } catch { setFeedback({ state: 'error', text: 'Could not read this file.' }) }
  }
  return (
    <>
      <div className="intro">
        <h1>Knowledge base</h1>
        <p className="field-hint">Project notes and documents are stored in this browser.</p>
      </div>
      <form className="panel composer" onSubmit={addNote}>
        <label className="sr-only" htmlFor="note">Project note</label>
        <textarea id="note" value={note} onChange={e => setNote(e.target.value)} placeholder="Write a project note…" rows={3} />
        <div className="composer-actions">
          <input hidden ref={upload} type="file" accept=".txt,.md" aria-label="Document file" onChange={e => {
            const file = e.target.files?.[0]
            e.target.value = ''
            if (file) void addDocument(file)
          }} />
          <button type="button" className="quiet-button" onClick={() => upload.current?.click()}>Upload document</button>
          <button className="primary-button" disabled={!note.trim()}>Add note</button>
        </div>
      </form>
      <div role="status" aria-live="polite" className="field-hint bot-line">
        {feedback && <Bot state={feedback.state} size="sm" />}
        {feedback?.text ?? 'Documents can be plain text or Markdown.'}
      </div>
      <section className="activity" aria-labelledby="entries-heading">
        <div className="section-head"><h2 id="entries-heading">Entries</h2>
          <input type="search" aria-label="Search entries" placeholder="Search entries" value={query} onChange={e => setQuery(e.target.value)} />
        </div>
        {filtered.length === 0 && <div className="bot-line empty-list"><Bot state="idle" size="md" />
          <p role="status">No matching entries.</p></div>}
        <ul className="entry-list">{filtered.map(entry => (
          <li className="panel entry" key={entry.id}>
            <div className="entry-meta"><span>{entry.source}</span>
              {entry.status && <span className="badge" data-status={entry.status === 'OK' ? 'completed' : 'failed'}>{entry.status}</span>}
              {entry.runId ? <a className="text-link" href={'#run/' + encodeURIComponent(entry.runId)}>
                Source run {entry.runId.slice(0, 8)}
              </a> : <span>No source run</span>}
            </div>
            <details><summary>{entry.title}</summary><p>{entry.content}</p></details>
          </li>
        ))}</ul>
      </section>
    </>
  )
}
