// Preview fixtures only. Step 13 will move prompt and session history to the backend
// and use them as project KB sources. Nothing here calls an agent, Git or an upload API.
const runKeyPrefix = 'nusa.preview-run.'
const entryKeyPrefix = 'nusa.preview-entry.'
export const projects = [
  { id: 'nusa', name: 'Nusa', repo: 'nusa' },
  { id: 'fieldnotes', name: 'Fieldnotes', repo: 'fieldnotes-web' },
] as const
export type ProjectId = (typeof projects)[number]['id']
export const outcomes = [
  { id: 'merged', label: 'Merged changes' },
  { id: 'queued', label: 'Queued for merge' },
  { id: 'broken', label: 'Broken branch' },
  { id: 'exhausted', label: 'Tier retries exhausted' },
] as const
export type Outcome = (typeof outcomes)[number]['id']
export const retryPerTier = 1

const steps = [
  { phase: 'planning', until: 1700 },
  { phase: 'editing', until: 4200 },
  { phase: 'testing', until: 6300 },
] as const

type Phase = (typeof steps)[number]['phase']
export const phases = steps.map(step => step.phase)
type RunEnd =
  | { status: 'stopped'; at: number }
  | { status: 'failed'; at: number; message: string }

export type PreviewRun = {
  id: string
  sessionId: string
  task: string
  startedAt: number
  projectId: ProjectId | null
  outcome: Outcome
  parentId?: string
  end?: RunEnd
}

export type RunState =
  | { status: 'clarifying' | 'reported'; phase: 'planning' }
  | { status: 'running'; phase: Phase; nextAt: number }
  | { status: 'completed'; phase: 'testing' }
  | (RunEnd & { phase: Phase })

export const runLabels = {
  clarifying: 'Waiting for project',
  reported: 'Queued for orchestrator',
  planning: 'Planning',
  editing: 'Editing files',
  testing: 'Running tests',
  completed: 'Completed',
  stopped: 'Stopped',
  failed: 'Failed',
}

export const sampleAgents = [
  { name: 'Add validation', file: 'src/validation/email.ts', tier: 'Small', evaluator: 'Validation evaluator' },
  { name: 'Cover edge cases', file: 'src/validation/email.test.ts', tier: 'Medium', evaluator: 'Test evaluator' },
] as const

export function getRunState(run: PreviewRun, now: number): RunState {
  if (!run.projectId) return { status: 'clarifying', phase: 'planning' }
  if (run.parentId) return { status: 'reported', phase: 'planning' }
  const elapsed = (run.end?.at ?? now) - run.startedAt
  const step = steps.find(({ until }) => elapsed < until)
  if (run.end) return { ...run.end, phase: step?.phase ?? 'testing' }
  if (!step && run.outcome === 'exhausted') {
    return { status: 'failed', phase: 'testing', at: run.startedAt + steps[2].until,
      message: 'The test subagent stopped after its final Large tier retry.' }
  }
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
      // Legacy Preview runs targeted nusa and did not record a merge outcome.
      const project = 'projectId' in value ? projects.find(p => p.id === value.projectId) : projects[0]
      if (!project && (!('projectId' in value) || value.projectId !== null)) return null
      const run: PreviewRun = {
        id: value.id, sessionId: value.sessionId, task: value.task, startedAt: value.startedAt,
        projectId: project?.id ?? null,
        outcome: ('outcome' in value && outcomes.find(o => o.id === value.outcome)?.id) || 'merged',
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

export const sampleChanges = [
  {
    path: sampleAgents[0].file,
    lines: [
      'export function isValidEmail(email: string) {',
      '  return /^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/.test(email.trim())',
      '}',
    ],
  },
  {
    path: sampleAgents[1].file,
    lines: [
      "import assert from 'node:assert/strict'",
      "import { test } from 'node:test'",
      "import { isValidEmail } from './email.ts'",
      '',
      "test('accepts an email address', () => {",
      "  assert.equal(isValidEmail('user@example.com'), true)",
      '})',
      '',
      "test('rejects an address with no domain', () => {",
      "  assert.equal(isValidEmail('user@'), false)",
      '})',
      '',
      "test('rejects an empty address', () => {",
      "  assert.equal(isValidEmail(''), false)",
      '})',
    ],
  },
]

export function createRun(task: string, projectId: ProjectId | null, outcome: Outcome, sessionId?: string): PreviewRun {
  const id = crypto.randomUUID()
  return { id, task, projectId, outcome, sessionId: sessionId ?? id, startedAt: Date.now() }
}

const branch = 'agent/email-tests'
const mergedSummary = 'Added email validation and covered valid and invalid inputs.'
const brokenSummary = 'The subtasks passed separately. The email test branch failed the combined tests.'
export const passedTests = '3 tests passed'
export const sampleBudget = 0.50
const tierCents = { Small: 1, Medium: 3, Large: 8 }
type Tier = keyof typeof tierCents
export const usd = (value: number) => '$' + value.toFixed(2)

export function getAgents(run: PreviewRun, state: RunState) {
  return sampleAgents.map((agent, index) => {
    const tier = agent.tier
    const phase = state.phase
    const status = state.status === 'completed' ? 'completed'
      : phase === 'planning' ? 'waiting'
      : phase === 'testing' && index === 0 ? 'completed'
      : state.status === 'running' ? phase : state.status
    const exhausted = status === 'failed' && run.outcome === 'exhausted'
    const tiers: Tier[] = []
    if (exhausted) {
      for (const level of [tier, 'Large'] as const) {
        for (let call = 0; call <= retryPerTier; call++) tiers.push(level)
      }
    } else if (status !== 'waiting') tiers.push(tier)
    const evaluation = status === 'completed' ? 'Passed' : status === 'failed' ? 'Failed' : 'Pending'
    return { ...agent, tier: tiers.at(-1) ?? tier, tiers, status, evaluation } as const
  })
}

export function getCost(run: PreviewRun, state: RunState) {
  const cents = new Map<Tier, number>()
  for (const agent of getAgents(run, state)) {
    for (const tier of agent.tiers) cents.set(tier, (cents.get(tier) ?? 0) + tierCents[tier])
  }
  return {
    total: Array.from(cents.values()).reduce((sum, n) => sum + n, 0) / 100,
    breakdown: Array.from(cents, ([tier, amount]) => ({ tier, amount: amount / 100 })),
  }
}

export function getLog(run: PreviewRun, state: RunState) {
  if (state.status === 'reported') return ['The orchestrator received the reported subtask.']
  if (state.status === 'clarifying') return ['Waiting for the target project.']
  const logs = ['Planning two subtasks.']
  if (state.phase !== 'planning') logs.push('Two agents started working in parallel.')
  if (state.phase === 'testing') logs.push('Started the email validation tests.')
  if (state.status === 'completed') logs.push('Both subagent evaluations passed.')
  if (state.status === 'failed') {
    if (run.outcome === 'exhausted') logs.push('Retried with prior context at each tier before stopping the subtask.')
    logs.push(state.message)
  }
  if (state.status === 'stopped') logs.push('You stopped the run.')
  return logs
}

export function getResult(run: PreviewRun, state: RunState) {
  if (state.status !== 'completed' && state.status !== 'stopped' && state.status !== 'failed') return null
  const merge = state.status !== 'completed' ? 'Not submitted'
    : run.outcome === 'broken' ? 'Failed' : run.outcome === 'queued' ? 'Queued' : 'Merged'
  const broken = merge === 'Failed'
  const summary = state.status === 'stopped' ? 'The run stopped before it produced a result.'
    : state.status === 'failed' ? state.message : broken ? brokenSummary : mergedSummary
  return { summary, merge, brokenBranch: broken ? branch : null, saved: state.status !== 'stopped',
    error: broken || state.status === 'failed', cost: getCost(run, state),
    childId: broken || (state.status === 'failed' && run.outcome === 'exhausted') ? run.id + '.report' : null }
}

// Deriving the queued child from its terminal parent keeps links stable across tabs and reloads.
export function withReportedTasks(runs: PreviewRun[], now: number): PreviewRun[] {
  return runs.flatMap(run => {
    if (run.outcome !== 'broken' && run.outcome !== 'exhausted') return [run]
    const result = getResult(run, getRunState(run, now))
    if (!result?.childId) return [run]
    return [run, { ...run, id: result.childId, parentId: run.id, startedAt: run.startedAt + steps[2].until,
      task: result.brokenBranch ? 'Repair the email test branch' : 'Resolve the failing email test subtask' }]
  }).sort((a, b) => b.startedAt - a.startedAt)
}

type AuthorSource = 'Document' | 'User input'
export type KnowledgeEntry = {
  id: string
  projectId: ProjectId
  source: AuthorSource | 'History' | 'Agent output'
  title: string
  content: string
  runId?: string
  status?: 'OK' | 'Error'
}

const sampleDocuments: KnowledgeEntry[] = [
  { id: 'nusa-guide', projectId: 'nusa', source: 'Document', title: 'Validation guidelines.md',
    content: 'Trim whitespace before checking an email address. Cover empty inputs and missing domains.' },
  { id: 'fieldnotes-note', projectId: 'fieldnotes', source: 'User input', title: 'Field notes',
    content: 'Draft notes should stay readable on small screens.' },
]

export function isEntryKey(key: string) { return key.startsWith(entryKeyPrefix) }

export function saveEntry(projectId: ProjectId, source: AuthorSource, title: string, content: string) {
  const entry = { id: crypto.randomUUID(), projectId, source, title, content }
  localStorage.setItem(entryKeyPrefix + entry.id, JSON.stringify(entry))
  return entry
}

export function readEntries(): KnowledgeEntry[] {
  const entries: KnowledgeEntry[] = []
  try {
    for (const [key, raw] of Object.entries(localStorage)) {
      if (!isEntryKey(key)) continue
      try {
        const value: unknown = JSON.parse(raw)
        if (typeof value !== 'object' || value === null || !('projectId' in value) ||
          !('id' in value) || !('source' in value) || !('title' in value) || !('content' in value)) continue
        const project = projects.find(p => p.id === value.projectId)
        if (project && typeof value.id === 'string' && key === entryKeyPrefix + value.id &&
          (value.source === 'Document' || value.source === 'User input') &&
          typeof value.title === 'string' && typeof value.content === 'string') {
          entries.push({ id: value.id, projectId: project.id, source: value.source, title: value.title, content: value.content })
        }
      } catch { /* Keep other entries if a stored document is unreadable. */ }
    }
  } catch { /* Sample documents remain available without browser storage. */ }
  return entries
}

export function projectKnowledge(projectId: ProjectId, entries: KnowledgeEntry[], runs: PreviewRun[], now: number) {
  const knowledge = [...entries, ...sampleDocuments].filter(entry => entry.projectId === projectId)
  for (const run of runs) {
    if (run.projectId !== projectId || run.parentId) continue
    const origin = { projectId, runId: run.id }
    knowledge.push({ ...origin, id: run.id + '.prompt', source: 'History', title: run.task, content: run.task })
    const result = getResult(run, getRunState(run, now))
    if (result?.saved) knowledge.push({ ...origin, id: run.id + '.output', source: 'Agent output',
      title: run.task, content: result.summary, status: result.error ? 'Error' : 'OK' })
  }
  return knowledge
}
