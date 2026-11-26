import { projects, type ProjectId } from './preview'

export function ProjectPicker({ value, onChange, optional = false, disabled = false }: {
  value: ProjectId | null
  onChange: (project: ProjectId | null) => void
  optional?: boolean
  disabled?: boolean
}) {
  return (
    <label className="field">
      Project
      <select value={value ?? ''} disabled={disabled} onChange={event => {
        onChange(projects.find(project => project.id === event.target.value)?.id ?? null)
      }}>
        {optional && <option value="">Choose later</option>}
        {projects.map(project => (
          <option key={project.id} value={project.id}>{project.name} · {project.repo}</option>
        ))}
      </select>
    </label>
  )
}
