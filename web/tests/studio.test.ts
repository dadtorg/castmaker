import assert from 'node:assert/strict'
import { test } from 'node:test'
import { StudioClient, StudioError, type Sender } from '../src/studio/api.ts'
import { StudioController } from '../src/studio/controller.ts'
import { characterBody, safeMediaPath, sceneBody, type Render, type StudioView } from '../src/studio/types.ts'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const empty: Sender = async input => json(input.includes('/cards') ? { cards: [] } : input.includes('/scenes') ? { scenes: [] }
  : input.includes('/gallery') ? { groups: [] } : { jobs: [] })
async function settle() { for (let count = 0; count < 80; count++) await Promise.resolve() }
function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no })
  return { promise, resolve, reject }
}

test('catalogue uses the source contracts and follows every scene page', async () => {
  const calls: string[] = []
  const client = new StudioClient(async (input, init) => {
    calls.push(input)
    assert.equal(init.method, 'GET')
    if (input.includes('/scenes')) return json(input.includes('cursor=')
      ? { scenes: [{ id: 'scene2' }], next_cursor: null } : { scenes: [{ id: 'scene1' }], next_cursor: 'next page' })
    return empty(input, init)
  })
  const library = await client.catalogue()
  assert.equal(library.scenes.length, 2)
  assert.ok(calls.every(path => path.startsWith('/api/studio/')))
  assert.ok(calls.includes('/api/studio/scenes?category=rpg&summary=true&limit=200&cursor=next%20page'))
})

test('an invalid or nonadvancing catalogue is a connection error rather than an empty library', async () => {
  const client = new StudioClient(async (input, init) => input.includes('/scenes')
    ? json({ scenes: [], next_cursor: 'stuck' }) : empty(input, init))
  await assert.rejects(client.catalogue(), /could not advance/)
})

test('mutations carry entity revisions and use explicit source production and stop endpoints', async () => {
  const calls: Array<{ path: string; method: string; body: unknown }> = []
  const client = new StudioClient(async (path, init) => {
    calls.push({ path, method: init.method!, body: JSON.parse(String(init.body)) })
    return json({ id: 'card_1', rev: 4 })
  })
  await client.updateCard('card/one', 3, { brief: 'Updated story' })
  await client.setCast('scene_1', 6, [{ card_id: 'card_1', outfit_id: null }])
  await client.produceScene('scene_1')
  await client.stopScene('scene_1')
  assert.deepEqual(calls[0], { path: '/api/studio/cards/card%2Fone', method: 'PATCH', body: { brief: 'Updated story', base_rev: 3 } })
  assert.deepEqual(calls[1]?.body, { base_rev: 6, cast: [{ card_id: 'card_1', outfit_id: null }] })
  assert.equal(calls[2]?.path, '/api/studio/scenes/scene_1/produce')
  assert.equal(calls[3]?.path, '/api/studio/scenes/scene_1/stop')
})

test('entity creation fixes RPG category without producing any image', async () => {
  const calls: Array<{ path: string; body: unknown }> = []
  const client = new StudioClient(async (path, init) => { calls.push({ path, body: JSON.parse(String(init.body)) }); return json({ id: 'saved' }) })
  await client.createCard({ name: 'Cartographer', age: 30, category: 'other' })
  await client.createScene({ title: 'Observatory' })
  assert.deepEqual(calls, [
    { path: '/api/studio/cards', body: { name: 'Cartographer', age: 30, category: 'rpg' } },
    { path: '/api/studio/scenes', body: { title: 'Observatory', category: 'rpg' } },
  ])
})

test('only four reads run concurrently and cancelled queued reads never reach the server', async () => {
  const pending: Array<ReturnType<typeof deferred<Response>>> = []
  let calls = 0
  const client = new StudioClient(async () => { calls++; const one = deferred<Response>(); pending.push(one); return one.promise })
  const reads = [0, 1, 2, 3].map(index => client.request('GET', `/cards/${index}`))
  const cancel = new AbortController()
  const fifth = client.card('never-requested', cancel.signal)
  const rejected = assert.rejects(fifth, error => error instanceof DOMException && error.name === 'AbortError')
  await settle(); assert.equal(calls, 4)
  cancel.abort()
  pending.forEach(one => one.resolve(json({ id: 'saved' })))
  await Promise.all(reads); await rejected
  assert.equal(calls, 4)
})

test('lost mutation replies are uncertain, never automatically repeated, and do not erase saved rows', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let writes = 0, saved = false
  const views: StudioView[] = []
  const client = new StudioClient(async (path, init) => {
    if (init.method === 'POST') { writes++; saved = true; throw new TypeError('connection lost') }
    if (path.includes('/cards')) return json({ cards: saved ? [{ id: 'created', name: 'Cartographer' }] : [] })
    return empty(path, init)
  })
  const controller = new StudioController(view => views.push(view), client)
  t.after(() => controller.stop())
  controller.start(); await settle()
  const result = await controller.act('Character saved.', connection => connection.createCard({ name: 'Cartographer' }))
  assert.deepEqual(result, { ok: false, uncertain: true, conflict: false })
  assert.equal(views.at(-1)?.cards[0]?.id, 'created')
  assert.match(views.at(-1)?.notice ?? '', /before repeating/)
  t.mock.timers.tick(30000); await settle()
  assert.equal(writes, 1)
})

test('optimistic conflicts refresh saved data without retrying or discarding the draft', async t => {
  const views: StudioView[] = []
  let writes = 0
  const client = new StudioClient(async (path, init) => {
    if (init.method === 'PATCH') { writes++; return json({ error: { code: 'conflict', message: 'The character changed.', detail: { server: { id: 'card1', rev: 2 } } } }, 409) }
    return empty(path, init)
  })
  const controller = new StudioController(view => views.push(view), client)
  t.after(() => controller.stop()); controller.start(); await settle()
  const result = await controller.act('Saved.', connection => connection.updateCard('card1', 1, { brief: 'My draft' }))
  assert.deepEqual(result, { ok: false, uncertain: false, conflict: true })
  assert.equal(writes, 1)
  assert.match(views.at(-1)?.notice ?? '', /edits are still in the form/)
})

test('closing Studio cancels its reads but does not cancel or repeat accepted job mutations', async () => {
  const posted = deferred<Response>()
  let mutationSignal: AbortSignal | null | undefined
  let notifications = 0
  const client = new StudioClient(async (path, init) => {
    if (init.method === 'POST') { mutationSignal = init.signal; return posted.promise }
    return empty(path, init)
  })
  const controller = new StudioController(() => notifications++, client)
  controller.start(); await settle()
  const running = controller.act('Queued.', connection => connection.produceScene('scene1'))
  await settle(); controller.stop()
  const before = notifications
  posted.resolve(json({ queued: 1 }))
  assert.equal((await running).ok, true)
  assert.equal(mutationSignal, undefined)
  assert.equal(notifications, before)
})

test('a late read from before a mutation cannot replace its refreshed saved state', async t => {
  const oldCards = deferred<Response>()
  const views: StudioView[] = []
  let reads = 0
  const client = new StudioClient(async (path, init) => {
    if (init.method === 'POST') return json({ id: 'fresh' })
    if (path.includes('/cards')) { reads++; return reads === 1 ? oldCards.promise : json({ cards: [{ id: 'fresh' }] }) }
    return empty(path, init)
  })
  const controller = new StudioController(view => views.push(view), client)
  t.after(() => controller.stop()); controller.start(); await settle()
  const action = controller.act('Saved.', connection => connection.createCard({ name: 'Fresh' }))
  await settle(); oldCards.resolve(json({ cards: [{ id: 'stale' }] }))
  await action
  assert.equal(views.at(-1)?.cards[0]?.id, 'fresh')
  assert.equal(views.some(view => view.cards[0]?.id === 'stale'), false)
})

test('a queued job removed by the server stays removed without a client-side restart', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const views: StudioView[] = []
  let cancelled = false
  const controller = new StudioController(view => views.push(view), new StudioClient(async (path, init) => {
    assert.equal(init.method, 'GET')
    if (path.includes('/jobs')) return json({ jobs: cancelled ? [] : [{ id: 'job1', state: 'queued', lane: 'render' }] })
    return empty(path, init)
  }))
  t.after(() => controller.stop()); controller.start(); await settle()
  cancelled = true; t.mock.timers.tick(2500); await settle()
  assert.deepEqual(views.at(-1)?.jobs, [])
})

test('media remains inside the studio media adapter', () => {
  const render = { file_path: 'renders/a portrait.png' } as Render
  assert.equal(safeMediaPath(render), '/api/studio/media/renders/a%20portrait.png')
  assert.equal(safeMediaPath(render, true), '/api/studio/media/thumb/tile/renders/a%20portrait.png')
  assert.equal(safeMediaPath({ ...render, media_url: 'https://external.example/image' }), safeMediaPath(render))
  assert.equal(safeMediaPath({ ...render, media_url: '/api/studio/media/%2e%2e/private' }), safeMediaPath(render))
  for (const path of ['../secret', '/private/file', 'renders/../../secret', 'renders\\secret']) assert.equal(safeMediaPath({ ...render, file_path: path }), '')
})

test('character age and scene limits are explicit, with no invented age', () => {
  assert.throws(() => characterBody({ name: 'Hero', age: '', brief: '' }), /exact character age/)
  assert.deepEqual(characterBody({ name: ' Hero ', age: '30', brief: ' Story ' }), { name: 'Hero', age: 30, brief: 'Story' })
  assert.throws(() => sceneBody({ title: 'Scene', brief: '', target_count: 0, aspect_ratio: '' }), /between 1 and 64/)
})

test('malformed successful mutation responses keep their outcome uncertain', async () => {
  const client = new StudioClient(async () => new Response('<html>Unavailable</html>', { status: 200 }))
  await assert.rejects(client.produceCard('card1'), error => error instanceof StudioError && error.uncertain)
})

test('server failures after a mutation preserve its uncertain outcome', async () => {
  const client = new StudioClient(async () => json({ detail: 'Service interrupted.' }, 503))
  await assert.rejects(client.produceScene('scene1'), error => error instanceof StudioError && error.uncertain && error.status === 503)
  await assert.rejects(client.scene('scene1'), error => error instanceof StudioError && !error.uncertain)
})

test('reconnect refusals remain actionable without claiming that a saved draft changed', async t => {
  const views: StudioView[] = []
  const controller = new StudioController(view => views.push(view), new StudioClient(async (path, init) => {
    if (init.method === 'POST') return json({ error: { code: 'conflict', message: 'Reconnect your services in setup.', detail: {} } }, 409)
    return empty(path, init)
  }))
  t.after(() => controller.stop()); controller.start(); await settle()
  const result = await controller.act('Queued.', client => client.produceCard('card1'))
  assert.deepEqual(result, { ok: false, uncertain: false, conflict: false })
  assert.equal(views.at(-1)?.error, 'Reconnect your services in setup.')
  assert.equal(views.at(-1)?.notice, '')
})

test('idle polling reconciles edits from another window at a bounded catalogue interval', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let now = 0, reads = 0, saved = false
  const views: StudioView[] = []
  const controller = new StudioController(view => views.push(view), new StudioClient(async (path, init) => {
    assert.equal(init.method, 'GET')
    if (path.includes('/cards')) { reads++; return json({ cards: saved ? [{ id: 'second-window' }] : [] }) }
    return empty(path, init)
  }), () => now)
  t.after(() => controller.stop()); controller.start(); await settle()
  saved = true
  for (let tick = 1; tick <= 6; tick++) { now = tick * 10000; t.mock.timers.tick(10000); await settle() }
  assert.equal(reads, 2)
  assert.equal(views.at(-1)?.cards[0]?.id, 'second-window')
})

test('restarting the mounted Studio immediately reads a fresh catalogue', async t => {
  const pending = deferred<Response>()
  let cards = 0
  const views: StudioView[] = []
  const controller = new StudioController(view => views.push(view), new StudioClient(async (path, init) => {
    if (path.includes('/cards') && ++cards === 1) return pending.promise
    if (path.includes('/cards')) return json({ cards: [{ id: 'current' }] })
    return empty(path, init)
  }))
  t.after(() => controller.stop())
  controller.start(); await settle(); controller.stop(); controller.start(); await settle()
  assert.equal(views.at(-1)?.cards[0]?.id, 'current')
  pending.resolve(json({ cards: [{ id: 'stale' }] })); await settle()
  assert.equal(views.at(-1)?.cards[0]?.id, 'current')
})
