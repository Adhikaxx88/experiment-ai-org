import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

let server, Graph, layout, allowed, Payload, frames, connect
const render = (component, props) => renderToStaticMarkup(createElement(component, props))
before(async () => {
  server = await createServer({ configFile: false, cacheDir: 'node_modules/.vite-live-test',
    server: { middlewareMode: true, hmr: false, watch: null }, appType: 'custom' })
  const load = name => server.ssrLoadModule('/src/live/' + name)
  ;({Graph, layout} = await load('Graph.tsx'))
  ;({Payload} = await load('Inbox.tsx'))
  ;({allowed} = await load('Live.tsx'))
  ;({frames, connect} = await load('transport.ts'))
})
after(async () => { await server?.close() })

const task = (id, ...depends_on) => ({
  task: {task_id:id, objective:'<script>test</script>', depends_on, done_when:[]}, status:'RUNNING',
})
test('fan-in, fan-out and unordered dependencies use real edges', () => {
  const tasks = [task('d','b','c'), task('c','a'), task('b','a'), task('a')]
  assert.equal(layout(tasks).nodes.get('d').level, 2)
  const html = render(Graph, {tasks})
  assert.equal(html.match(/marker-end=/g).length, 4)
  assert.ok(!html.includes('<script>'))
})
test('missing parents and cycles are not presented as valid plans', () => {
  for (const tasks of [[task('a','x')], [task('a','b'),task('b','a')]]) {
    assert.match(render(Graph,{tasks}), /Invalid dependencies/)
  }
  assert.match(render(Graph,{tasks:[]}), /No tasks/)
})
test('approval presents complete, escaped arguments and policy', () => {
  const request = {actor:'human', args:{input_refs:['x'],amount_cents:80000}, idempotency_key:'order-20'}
  const html = render(Payload,{approval:{request,policy_version:'policy-1',binding_hash:'<unsafe>'}})
  assert.ok(html.includes(JSON.stringify(request,null,2).replaceAll('"','&quot;')))
  assert.ok(html.includes('policy-1') && !html.includes('<unsafe>'))
})
test('owner, auditor, approver and worker routes are disjoint', () => {
  for (const [role,access] of Object.entries({owner:[0,1], auditor:[1], approver:[2], admin:[], worker:[]})) {
    assert.deepEqual([0,1,2].filter(i => allowed({role},i)),access)
  }
})
const frame = 'id: 2\nevent: run.created\ndata: {"run_id":"a","project_id":"p","kind":"run.created","seq":2}\n\n'
test('resume cursor survives fragmented frames and status without ID', async () => {
  const raw = frame + 'event: run.status\ndata: {"run_id":"a","project_id":"p","state_version":4}\n\n'
  const stream = new ReadableStream({start(c) {
    for (const char of raw) c.enqueue(new TextEncoder().encode(char))
    c.close()
  }})
  const data = await Array.fromAsync(frames(new Response(stream),'a','p',1))
  assert.deepEqual(data.map(msg => msg.seq ?? msg.state_version),[2,4])
})
test('reject replay, skipped events and crossed scopes', async () => {
  for (const args of [['a','p',2],['a','p',0],['a','other',1],['other','p',1]]) {
    await assert.rejects(Array.fromAsync(frames(new Response(frame),...args)))
  }
})
test('reject stale approval and never put a grant into the URL', async t => {
  t.mock.method(globalThis,'fetch',async (url,opts) => {
    assert.equal(url,'/api/v1/runs/one/approvals/two')
    assert.equal(opts.headers.get('Authorization'),'Bearer ephemeral')
    return Response.json({binding_hash:'new'},{headers:{ETag:'"old"'}})
  })
  await assert.rejects(connect('ephemeral',()=>{}).approval('one','two'), /binding mismatch/)
})
