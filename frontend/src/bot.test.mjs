import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

let server
let Bot
before(async () => {
  server = await createServer({
    configFile: false,
    cacheDir: 'node_modules/.vite-bot-test',
    server: { middlewareMode: true, hmr: false, watch: null },
    appType: 'custom',
  })
  Bot = (await server.ssrLoadModule('/src/bot.tsx')).Bot
})
after(async () => { await server?.close() })

const descriptions = {
  idle: 'waiting', planning: 'planning', editing: 'editing files', testing: 'checking tests',
  done: 'finished', error: 'problem', asking: 'asking a question', stopped: 'stopped',
}
const labels = new Set()
for (const [state, description] of Object.entries(descriptions)) {
  test(state + ' renders an accessible SVG with a distinct description', () => {
    const svg = renderToStaticMarkup(createElement(Bot, { state, size: 'lg' }))
    assert.match(svg, /^<svg\b/)
    assert.match(svg, /role="img"/)
    assert.ok(svg.includes('data-state="' + state + '"') && svg.includes('data-size="lg"'))
    const label = svg.match(/aria-label="([^"]+)"/)?.[1]
    assert.ok(label?.startsWith('Nusagent ') && label.includes(description))
    assert.ok(!labels.has(label))
    labels.add(label)
  })
}
