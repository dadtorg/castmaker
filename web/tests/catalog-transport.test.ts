import assert from 'node:assert/strict'
import { after, test, type TestContext } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'

                                                                                           
                                                                                          
const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castden-catalog-transport-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))
let built = 0
async function load() {
  const outfile = join(bundleRoot, `api${++built}.cjs`)
  await build({
    entryPoints: [join(webRoot, 'src/catalog/api.ts')], outfile, bundle: true, platform: 'node', format: 'cjs',
    logLevel: 'silent',
    plugins: [{ name: 'quiet-telemetry', setup(builder) {
      builder.onResolve({ filter: /\/telemetry$/ }, args => ({ path: args.path, namespace: 'fake' }))
      builder.onLoad({ filter: /.*/, namespace: 'fake' }, () => ({ contents: 'export const record = () => {}', loader: 'js' }))
    } }],
  })
  return createRequire(import.meta.url)(outfile)
}

interface Deferred<T> { promise: Promise<T>; resolve: (value: T) => void; reject: (reason?: unknown) => void }
function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no })
  return { promise, resolve, reject }
}
const drain = async () => { for (let i = 0; i < 8; i++) await Promise.resolve() }
const response = (value: unknown) => ({ ok: true, status: 200, headers: { get: () => null }, text: async () => JSON.stringify(value), json: async () => value })
interface Call extends Deferred<unknown> { url: string; options: RequestInit }

function transport(t: TestContext): Call[] {
  const calls: Call[] = []
  t.mock.method(globalThis, 'fetch', (url: string, options: RequestInit) => {
    const call: Call = { url, options, ...deferred<unknown>() }
    calls.push(call)
    options.signal?.addEventListener('abort', () => call.reject(options.signal?.reason), { once: true })
    return call.promise
  })
  return calls
}
function clock(t: TestContext) {
  let now = 0
  let id = 0
  const timers = new Map<number, { task: () => void; at: number }>()
  t.mock.method(globalThis, 'setTimeout', (task: () => void, delay = 0) => { timers.set(++id, { task, at: now + delay }); return id })
  t.mock.method(globalThis, 'clearTimeout', (key: number) => timers.delete(key))
  return {
    timers,
    async advance(ms: number) {
      now += ms
      for (const [key, item] of [...timers]) {
        if (item.at <= now && timers.has(key)) { timers.delete(key); item.task() }
      }
      await drain()
    },
  }
}

test('background reads leave navigation capacity and interactive callers promote shared queued reads', async t => {
  const { api } = await load()
  const calls = transport(t)
  const a = api.get('/api/a', { priority: 'background' })
  const b = api.get('/api/b', { priority: 'background' })
  const c = api.get('/api/c', { priority: 'background' })
  assert.equal(calls.length, 2)
  const foreground = api.get('/api/detail')
  assert.equal(calls.length, 3)
  assert.strictEqual(api.get('/api/c'), c, 'a user attaching to a queued read promotes the same request')
  assert.deepEqual(calls.map(call => call.url), ['/api/studio/a', '/api/studio/b', '/api/studio/detail', '/api/studio/c'])
  const last = api.get('/api/last')
  assert.equal(calls.length, 4)
  calls[0]!.resolve(response('a'))
  await drain()
  assert.equal(calls[4]!.url, '/api/studio/last')
  for (const call of calls.slice(1)) call.resolve(response(call.url))
  await Promise.all([a, b, c, foreground, last])
  await drain()
})

test('aborting an obsolete queued filter never starts it or cancels another reader', async t => {
  const { api } = await load()
  const calls = transport(t)
  const busy = Array.from({ length: 4 }, (_, i) => api.get('/api/busy/' + i))
  const controller = new AbortController()
  const obsolete = api.get('/api/search?q=old', { signal: controller.signal })
  const rejected = assert.rejects(obsolete, (error: Error) => error.name === 'AbortError')
  controller.abort()
  await rejected
  const next = api.get('/api/search?q=new')
  calls[0]!.resolve(response({}))
  await drain()
  assert.equal(calls.at(-1)!.url, '/api/studio/search?q=new')
  assert.equal(calls.some(call => call.url.includes('old')), false)
  for (const call of calls) call.resolve(response({}))
  await Promise.all([...busy, next])
  await drain()
})

test('GET deadlines release capacity, while mutations remain distinct and are never retried', async t => {
  const { api, ApiError } = await load()
  const calls = transport(t)
  const time = clock(t)
  const read = api.get('/api/slow')
  const readFailure = assert.rejects(read, (error: { code?: string }) => error instanceof ApiError && error.code === 'read_timeout')
  const first = api.post('/api/write', { value: 1 })
  const second = api.post('/api/write', { value: 1 })
  assert.equal(calls.length, 3)
  assert.equal(calls[1]!.options.signal, undefined)
  await time.advance(20000)
  await readFailure
  assert.equal(calls.length, 3, 'no request was automatically repeated')
  calls[1]!.resolve(response('first'))
  calls[2]!.resolve(response('second'))
  assert.deepEqual(await Promise.all([first, second]), ['first', 'second'])
})

test('a refresh after a mutation cannot join a stale read from before the mutation', async t => {
  const { api } = await load()
  const calls = transport(t)
  const before = api.get('/api/scene')
  const write = api.patch('/api/scene', { title: 'updated' })
  calls[1]!.resolve(response({ title: 'updated' }))
  await write
  const later = api.get('/api/scene')
  assert.notStrictEqual(before, later)
  assert.equal(calls.length, 3)
  calls[0]!.resolve(response({ title: 'old' }))
  calls[2]!.resolve(response({ title: 'updated' }))
  await before
  assert.deepEqual(await later, { title: 'updated' })
})

test('polls wait for reconciliation before scheduling another heartbeat and stop cleanly', async t => {
  const { pollAfterCompletion } = await load()
  const time = clock(t)
  const calls: Deferred<void>[] = []
  const stop = pollAfterCompletion(() => { const call = deferred<void>(); calls.push(call); return call.promise }, 1500)
  assert.equal(calls.length, 1)
  await time.advance(60000)
  assert.equal(calls.length, 1)
  calls[0]!.resolve()
  await drain()
  await time.advance(1499)
  assert.equal(calls.length, 1)
  await time.advance(1)
  assert.equal(calls.length, 2)
  stop()
  calls[1]!.resolve()
  await drain()
  await time.advance(60000)
  assert.equal(calls.length, 2)
  assert.equal(time.timers.size, 0)
})
