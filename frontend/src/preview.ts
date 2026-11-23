const runKeyPrefix = 'nusa.preview-run.'

const steps = [
  { phase: 'planning', until: 1700 },
  { phase: 'editing', until: 4200 },
  { phase: 'testing', until: 6300 },
] as const

type Phase = (typeof steps)[number]['phase']
type RunEnd =
  | { status: 'stopped'; at: number }
  | { status: 'failed'; at: number; message: string }

export type PreviewRun = {
  id: string
  sessionId: string
  task: string
  startedAt: number
  end?: RunEnd
}

export type RunState =
  | { status: 'running'; phase: Phase; nextAt: number }
  | { status: 'completed'; phase: 'testing' }
  | (RunEnd & { phase: Phase })

export const runLabels = {
  planning: 'Planning',
  editing: 'Editing files',
  testing: 'Running tests',
  completed: 'Completed',
  stopped: 'Stopped',
  failed: 'Failed',
}

export const sampleAgents = [
  { name: 'Add validation', file: 'src/validation/email.ts', tier: 'Small' },
  { name: 'Cover edge cases', file: 'src/validation/email.test.ts', tier: 'Small' },
]

export function getRunState(run: PreviewRun, now: number): RunState {
  const elapsed = (run.end?.at ?? now) - run.startedAt
  const step = steps.find(({ until }) => elapsed < until)
  if (run.end) return { ...run.end, phase: step?.phase ?? 'testing' }
  if (!step) return { status: 'completed', phase: 'testing' }
  return { status: 'running', phase: step.phase, nextAt: run.startedAt + step.until }
}

function isRunEnd(value: unknown): value is RunEnd {
  return typeof value === 'object' && value !== null &&
    'at' in value && typeof value.at === 'number' && Number.isFinite(value.at) &&
    'status' in value && (
      value.status === 'stopped' ||
      (value.status === 'failed' && 'message' in value && typeof value.message === 'string')
    )
}

function parseRun(raw: string): PreviewRun | null {
  try {
    const value: unknown = JSON.parse(raw)
    if (
      typeof value === 'object' && value !== null &&
      'id' in value && typeof value.id === 'string' &&
      'sessionId' in value && typeof value.sessionId === 'string' &&
      'task' in value && typeof value.task === 'string' &&
      'startedAt' in value && typeof value.startedAt === 'number' &&
      Number.isFinite(value.startedAt) && Math.abs(value.startedAt) <= 8.64e15
    ) {
      const run = {
        id: value.id, sessionId: value.sessionId, task: value.task, startedAt: value.startedAt,
      }
      if (!('end' in value)) return run
      if (isRunEnd(value.end)) return { ...run, end: value.end }
    }
  } catch {
    // Ignore unreadable entries and keep the other runs.
  }
  return null
}

export function isPreviewRunKey(key: string): boolean {
  return key.startsWith(runKeyPrefix)
}

export function readPreviewRuns(): PreviewRun[] {
  try {
    const runs = Object.entries(localStorage).flatMap(([key, value]) => {
      if (!isPreviewRunKey(key)) return []
      const run = parseRun(value)
      return run && key === runKeyPrefix + run.id ? [run] : []
    })
    return runs.sort((a, b) => b.startedAt - a.startedAt)
  } catch {
    return []
  }
}

export function savePreviewRun(run: PreviewRun) {
  try {
    localStorage.setItem(runKeyPrefix + run.id, JSON.stringify(run))
  } catch {
    // The current tab still keeps the run in memory.
  }
}
