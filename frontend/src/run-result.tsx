import { getResult, passedTests, sampleChanges, usd, type PreviewRun, type RunState } from './preview'
import { Bot } from './bot'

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

export function RunResult({ run, state }: { run: PreviewRun; state: RunState }) {
  const result = getResult(run, state)
  if (!result) return null
  return (
    <section className="activity result" aria-labelledby="result-title">
      <h2 id="result-title">Result</h2>
      <div className="panel result-panel">
        <div className="result-summary">
          <Bot size="md" state={result.error ? 'error' : state.status === 'stopped' ? 'stopped' : 'done'} />
          <div><p className="result-note">Sample output</p>
            <p role="status" aria-live="polite" className={result.error ? 'run-error' : undefined}>{result.summary}</p>
          </div>
        </div>
        {state.status === 'completed' && <p className="badge" data-status={result.error ? 'failed' : 'completed'}>
          {result.error ? 'Combined tests failed' : passedTests}
        </p>}
        <div className="cost-line"><h3>Run cost</h3><strong>{usd(result.cost.total)}</strong></div>
        {result.cost.breakdown.length > 0 && <dl className="tier-costs">{result.cost.breakdown.map(({ tier, amount }) => (
          <div key={tier}><dt>{tier}</dt><dd>{usd(amount)}</dd></div>
        ))}</dl>}
        <dl className="destinations">
          <div><dt>Shown to you</dt><dd>Yes</dd></div>
          <div><dt>Merged to git <small className="agent-meta">via merge queue</small></dt><dd data-status={result.merge}>{result.merge}</dd></div>
          <div><dt>Saved to KB</dt><dd>{result.saved ? 'Yes' : 'No'}</dd></div>
        </dl>
        {result.brokenBranch && <p className="run-error">Broken branch · <code>{result.brokenBranch}</code></p>}
        {result.childId && <div className="report-note"><p>Reported to orchestrator as a new task</p>
          <a className="text-link" href={'#run/' + encodeURIComponent(result.childId)}>Open new task</a></div>}
        {state.status === 'completed' && (
          <>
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
