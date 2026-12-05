import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'

const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castmaker-data-speed-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))

const answer = JSON.parse(await readFile(new URL('./fixtures/perf-answer.json', import.meta.url), 'utf8')) as Record<string, any>
const seed: [string, string] = ['useState<PerfReport | null>(null)', 'useState<PerfReport | null>(globalThis.__perfAnswer ?? null)']

const entry = `
  import React from 'react';
  import {renderToStaticMarkup} from 'react-dom/server';
  import {Speed} from './src/catalog/components/DataPanel';
  export function speed(answer) {
    globalThis.__perfAnswer = answer;
    return renderToStaticMarkup(React.createElement(Speed, {cat: 'rpg', w: {theme: 'RPG'}}));
  }
`
await build({
  stdin: { contents: entry, resolveDir: webRoot, loader: 'tsx' },
  bundle: true, platform: 'node', format: 'cjs', outfile: join(bundleRoot, 'speed.cjs'),
  logLevel: 'silent', jsx: 'automatic',
  plugins: [{ name: 'seeded-speed', setup(builder) {
    builder.onLoad({ filter: /\/catalog\/components\/DataPanel\.tsx$/ }, async args => {
      const source = await readFile(args.path, 'utf8')
      assert.equal(source.split(seed[0]).length, 2, 'the Speed answer state must match exactly once')
      return { contents: source.replace(seed[0], seed[1]) + '\nexport { Speed };', loader: 'tsx' }
    })
  } }],
})
const require = createRequire(import.meta.url)
const bundle = require(join(bundleRoot, 'speed.cjs')) as { speed: (answer: unknown) => string }

const descriptors = ['window', 'document', 'fetch'].map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)] as const)
Object.defineProperties(globalThis, {
  window: { configurable: true, value: { location: { hash: '', search: '' }, innerWidth: 1280, innerHeight: 900 } },
  document: { configurable: true, value: { documentElement: { lang: 'en', dir: 'ltr' } } },
  fetch: { configurable: true, value: () => { throw new Error('Rendering must not send requests') } },
})
after(() => {
  for (const [key, descriptor] of descriptors) {
    if (descriptor) Object.defineProperty(globalThis, key, descriptor)
    else Reflect.deleteProperty(globalThis, key)
  }
  Reflect.deleteProperty(globalThis, '__perfAnswer')
})

test('the Speed panel draws the real /perf answer, writer models included', () => {
  const html = bundle.speed(answer)
  const model = answer.writer.models[0].model as string
  assert.ok(html.includes(model), 'the writer table names the model the server reported')
  assert.ok(html.includes(answer.db.origins[0].origin as string), 'the page table names the first origin')
})

test('a short /perf answer draws empty tables instead of taking the screen down', () => {
  const short = {
    db: { since: null, statements: 0, p50_ms: 0, p95_ms: 0, slow: 0, slow_ms: 0 },
    steps: { hours: 24, category: 'rpg' },
    writer: { hours: 24, calls: 0 },
  }
  assert.doesNotThrow(() => bundle.speed(short))
  assert.doesNotThrow(() => bundle.speed({ ...answer, writer: { hours: 24, calls: 0, writers: [] } }))
})
