import type { TaskList } from './generated'

// Kahn layers keep every edge left-to-right even when siblings arrive out of order.
export function layout(items: TaskList) {
  const nodes = new Map(items.map(({task}, i) => [task.task_id, {
    i, level: 0, row: 0, remaining: task.depends_on.length, children: [] as string[],
  }]))
  if (nodes.size !== items.length) return
  for (const { task } of items) for (const parent of task.depends_on) {
    if (!nodes.has(parent)) return
    nodes.get(parent)!.children.push(task.task_id)
  }
  const queue = [...nodes.values()].filter(n => n.remaining === 0)
  const counts: number[] = []
  for (const node of queue) {
    node.row = counts[node.level] || 0
    counts[node.level] = node.row + 1
    for (const id of node.children) {
      const child = nodes.get(id)!
      child.level = Math.max(child.level, node.level + 1)
      if (--child.remaining === 0) queue.push(child)
    }
  }
  if (queue.length !== items.length) return
  return { nodes, width: counts.length * 240, height: Math.max(0, ...counts) * 116 }
}

export function Graph({ tasks }: { tasks: TaskList }) {
  if (!tasks.length) return <p>No tasks have been recorded.</p>
  const graph = layout(tasks)
  if (!graph) return <p role="alert">Invalid dependencies. Refresh this run.</p>
  const {nodes,width,height} = graph
  return <>
    <div className="graph" tabIndex={0} aria-label="Task dependencies">
      <div className="relative" style={{ width,height }}>
        <svg width={width} height={height} aria-hidden="true">
          <defs><marker id="edge" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M0 0 L8 4 L0 8Z" fill="var(--accent)" />
          </marker></defs>
          {tasks.map(({task}) => task.depends_on.map(id => {
            const start = nodes.get(id)!, end = nodes.get(task.task_id)!
            const x = start.level*240+194, y = start.row*116+46
            const u = end.level*240-2, v = end.row*116+46
            return <path key={id+task.task_id} d={`M${x},${y} C${x+26},${y} ${u-26},${v} ${u},${v}`}
              stroke="var(--accent)" strokeWidth="1.6" fill="none" markerEnd="url(#edge)" />
          }))}
        </svg>
        {tasks.map(({task,status}, i) => {
          const n = nodes.get(task.task_id)!
          return <button type="button" onClick={() => {
            const item = document.getElementById('task-' + i) as HTMLDetailsElement
            item.open = true
            item.scrollIntoView({ block: 'nearest' })
          }} key={task.task_id} className="node" style={{ left:n.level*240,top:n.row*116 }}>
            <small>{i+1} · {status}</small><b>{task.objective}</b>
          </button>
        })}
      </div>
    </div>
    {tasks.map(({task,status}, i) => <details id={'task-'+i} key={task.task_id}>
      <summary>{i+1}. {task.objective} · {status}</summary>
      <code>{task.task_id}</code>
      <p>Depends on {task.depends_on.map(id => nodes.get(id)!.i+1).join(', ') || 'no other task'}</p>
      <p>{task.capability} · {task.workspace} · {task.attempt_limit} attempts allowed</p>
      {task.done_when.map((line,j) => <p key={j}>{line}</p>)}
    </details>)}
  </>
}
