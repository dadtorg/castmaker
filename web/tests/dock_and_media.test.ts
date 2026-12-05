import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const webRoot = fileURLToPath(new URL('..', import.meta.url))
const result = await build({
  stdin: {
    contents: "export { mediaIsMissing } from './src/catalog/components/plate.tsx'; export { plainFault } from './src/catalog/components/JobDock.tsx'",
    resolveDir: webRoot, loader: 'ts',
  },
  bundle: true, write: false, platform: 'node', format: 'cjs', logLevel: 'silent', jsx: 'automatic',
  external: ['react', 'react-dom'], loader: { '.css': 'empty', '.svg': 'empty', '.png': 'empty' },
})
const store = new Map();
(globalThis as any).localStorage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v), removeItem: (k: string) => store.delete(k) }
const module: { exports: Record<string, any> } = { exports: {} }
new Function('module', 'exports', 'require', result.outputFiles[0]!.text)(module, module.exports, createRequire(import.meta.url))
const { mediaIsMissing, plainFault } = module.exports

test('a missing image is asked once per page load, then stays missing', async () => {
  const asked: string[] = []
  const answers: Record<string, number> = { '/gone.png': 404, '/flaky.png': 503 };
  (globalThis as any).fetch = async (url: string) => { asked.push(url); return { status: answers[url] ?? 200 } }
  assert.equal(await mediaIsMissing('/gone.png'), true)
  assert.equal(await mediaIsMissing('/gone.png'), true)
  assert.deepEqual(asked, ['/gone.png'], 'the second look costs no request')
  assert.equal(await mediaIsMissing('/flaky.png'), false, 'a server that is busy is not a missing file')
})

test('errors from a lost machine read in plain words, and the rest keep their own text', () => {
  assert.equal(plainFault('ComfyRenderUnreachable: The original submission could not be reconciled.'),
    'The machine stopped while this was rendering. Retry renders it again.')
  assert.equal(plainFault('MachineStopped: No rented machine is running.'),
    'The machine stopped while this was rendering. Retry renders it again.')
  assert.equal(plainFault('Rendering was interrupted before its result arrived. The renderer may still finish that request.'),
    'Castmaker closed while this was rendering. Retry renders it again.')
  assert.equal(plainFault('ValueError: a broken prompt'), '')
})

test('the queue dock shows image renders first, then the writer, and no lab lane', () => {
  const dock = readFileSync(new URL('../src/catalog/components/JobDock.tsx', import.meta.url), 'utf8')
  assert.match(dock, /const lanes = \[\s*'render',\s*'writer',/)
  assert.match(dock, /const DOCK_SKIPS = \['render', 'writer', 'lab'\]/)
})
