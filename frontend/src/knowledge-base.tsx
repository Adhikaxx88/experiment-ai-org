import { useRef, useState, type FormEvent } from 'react'
import { projects, saveEntry, type KnowledgeEntry, type ProjectId } from './preview'
import { ProjectPicker } from './project-picker'

export function KnowledgeBase({ projectId, onProject, entries, onAdd }: {
  projectId: ProjectId
  onProject: (id: ProjectId) => void
  entries: KnowledgeEntry[]
  onAdd: (entry: KnowledgeEntry) => void
}) {
  const [query, setQuery] = useState('')
  const [note, setNote] = useState('')
  const [message, setMessage] = useState('')
  const upload = useRef<HTMLInputElement>(null)
  const filtered = entries.filter(entry =>
    [entry.title, entry.content, entry.source, entry.status, entry.runId].join(' ').toLowerCase().includes(query.trim().toLowerCase()))
  const project = projects.find(p => p.id === projectId)
  function add(source: 'Document' | 'User input', title: string, content: string) {
    try {
      onAdd(saveEntry(projectId, source, title, content))
      setMessage('Added to ' + project?.name + '.')
      return true
    } catch {
      setMessage('Could not save this entry in browser storage.')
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
      setMessage('Choose a plain text or Markdown file.')
      return
    }
    try {
      const content = await file.text()
      if (!content.trim()) { setMessage('The document is empty.'); return }
      add('Document', file.name, content)
    } catch { setMessage('Could not read this file.') }
  }
  return (
    <>
      <div className="intro"><p className="preview-label"><span className="badge">Preview</span>Stored in this browser.</p>
        <h1>Knowledge base</h1>
      </div>
      <div className="kb-project"><ProjectPicker value={projectId} onChange={id => id && onProject(id)} /></div>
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
      <p role="status" className="field-hint">{message || 'Documents can be plain text or Markdown.'}</p>
      <section className="activity" aria-labelledby="entries-heading">
        <div className="section-head"><h2 id="entries-heading">Entries</h2>
          <input type="search" aria-label="Search entries" placeholder="Search entries" value={query} onChange={e => setQuery(e.target.value)} />
        </div>
        {filtered.length === 0 && <p className="field-hint">No matching entries.</p>}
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
