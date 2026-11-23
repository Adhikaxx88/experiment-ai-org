import { sampleAgents, type RunState } from './preview'

function addedFileDiff(path: string, lines: string[]): string[] {
  return [
    'diff --git a/' + path + ' b/' + path,
    'new file mode 100644',
    '--- /dev/null',
    '+++ b/' + path,
    '@@ -0,0 +1,' + lines.length + ' @@',
    ...lines.map((line) => '+' + line),
  ]
}

const sampleChanges = [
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

export function RunResult({ state }: { state: Exclude<RunState, { status: 'running' }> }) {
  return (
    <section className="activity result" aria-labelledby="result-title">
      <h2 id="result-title">Result</h2>
      <div className="panel result-panel">
        {state.status === 'failed' && <p role="alert" className="run-error">{state.message}</p>}
        {state.status === 'stopped' && <p>The run stopped before it produced a result.</p>}
        {state.status === 'completed' && (
          <>
            <div className="result-summary">
              <div>
                <p className="result-note">Sample output</p>
                <p>Added email validation and covered valid and invalid inputs.</p>
              </div>
              <span className="badge" data-status="completed">3 tests passed</span>
            </div>
            <h3>Files changed</h3>
            <div className="changed-files">
              {sampleChanges.map(({ path, lines }) => (
                <details key={path} className="changed-file">
                  <summary>
                    <span className="file-path">{path}</span>
                    <span className="diff-count" aria-label={lines.length + ' lines added'}>+{lines.length}</span>
                  </summary>
                  <pre tabIndex={0} aria-label={'Diff for ' + path}><code>
                    {addedFileDiff(path, lines).map((line, index) => (
                      <span key={index} className={line.startsWith('+') && !line.startsWith('+++') ? 'diff-addition' : undefined}>
                        {line}{'\n'}
                      </span>
                    ))}
                  </code></pre>
                </details>
              ))}
            </div>
          </>
        )}
      </div>
    </section>
  )
}
