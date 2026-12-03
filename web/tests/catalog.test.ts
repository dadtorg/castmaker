import assert from 'node:assert/strict'
import { test } from 'node:test'
import { build } from 'esbuild'
import { fileURLToPath } from 'node:url'

async function load(name: string) {
  const result = await build({
    entryPoints: [fileURLToPath(new URL(`../src/catalog/${name}.ts`, import.meta.url))],
    bundle: true, write: false, platform: 'node', format: 'esm', logLevel: 'silent',
  })
  return import(`data:text/javascript;base64,${Buffer.from(result.outputFiles[0]!.text).toString('base64')}`)
}
const transport = await load('api')
const diff = await load('promptDiff')
const roster = await load('rosterStats')
const organise = await load('organise')

function browserClock() {
  const before = Object.getOwnPropertyDescriptor(globalThis, 'window')
  Object.defineProperty(globalThis, 'window', { configurable: true, value: {
    setTimeout: () => 1, clearTimeout: () => undefined,
  } })
  return () => {
    if (before) Object.defineProperty(globalThis, 'window', before)
    else Reflect.deleteProperty(globalThis, 'window')
  }
}

test('catalogue requests stay within the local Studio namespace', () => {
  assert.equal(transport.catalogPath('/api/cards?category=rpg'), '/api/studio/cards?category=rpg')
  assert.equal(transport.catalogPath('/api/studio/meta'), '/api/studio/meta')
  for (const path of ['https://example.invalid/api/cards', '//example.invalid/api/cards',
    '/api/../settings', '/api/%2e%2e/settings', '/api/cards%2F..', '/api/cards\\settings']) {
    assert.throws(() => transport.catalogPath(path))
  }
})

test('catalogue media keeps browsing tiers and escapes filenames', () => {
  assert.equal(transport.mediaUrl('renders/my frame.jpg'), '/api/studio/media/renders/my%20frame.jpg')
  for (const tier of ['wall', 'tile', 'grid', 'plate']) {
    assert.equal(transport.thumbUrl('renders/frame.jpg', tier), `/api/studio/media/thumb/${tier}/renders/frame.jpg`)
  }
  for (const path of ['../catalog.db', 'renders/../catalog.db', '/etc/passwd', 'renders\\file.jpg']) {
    assert.throws(() => transport.mediaUrl(path))
  }
})

test('catalogue writes preserve revisions and never retry an uncertain response', async t => {
  t.after(browserClock())
  let count = 0
  t.mock.method(globalThis, 'fetch', async (url: string, init: RequestInit) => {
    count++
    assert.equal(url, '/api/studio/cards/card_example')
    assert.equal(init.method, 'PATCH')
    assert.equal(init.credentials, 'same-origin')
    assert.equal(init.redirect, 'error')
    assert.deepEqual(JSON.parse(String(init.body)), { base_rev: 3, brief: 'A stargazer.' })
    throw new TypeError('Synthetic connection loss')
  })
  await assert.rejects(transport.api.patch('/api/cards/card_example', { base_rev: 3, brief: 'A stargazer.' }))
  assert.equal(count, 1)
})

test('catalogue deduplicates simultaneous reads and preserves conflict details', async t => {
  t.after(browserClock())
  let calls = 0
  t.mock.method(globalThis, 'fetch', async () => {
    calls++
    return new Response(JSON.stringify({ cards: [] }))
  })
  await Promise.all([transport.api.get('/api/cards?category=rpg'), transport.api.get('/api/cards?category=rpg')])
  assert.equal(calls, 1)
  t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({ error: {
    code: 'conflict', message: 'A newer edit is saved.', detail: { server: { id: 'card_example', rev: 5 } },
  } }), { status: 409 }))
  await assert.rejects(transport.api.patch('/api/cards/card_example', { base_rev: 3 }), (error: unknown) => {
    assert.ok(error instanceof transport.ApiError)
    assert.equal((error as { detail: { server: { rev: number } } }).detail.server.rev, 5)
    return true
  })
})

test('prompt differences preserve both texts across additions and removals', () => {
  const before = 'A quiet castle above the clouds'
  const after = 'A ruined castle beneath bright stars'
  const result = diff.diffWords(before, after) as Array<{ text: string; state: string }>
  assert.equal(result.filter(op => op.state !== 'add').map(op => op.text).join(''), before)
  assert.equal(result.filter(op => op.state !== 'del').map(op => op.text).join(''), after)
  assert.ok(diff.changed(result) > 0)
})

test('a set that just rendered sorts to the top, as a full refresh would put it', () => {
  const render = (created_at: string) => ({ created_at })
  const group = (scene_id: string, ...timestamps: string[]) => ({
    scene_id, set_no: 1, title: scene_id, style: '', intensity: 1, aspect_ratio: '1:1',
    rendered_count: timestamps.length, image_count: timestamps.length,
    items: [{
      image_id: `${scene_id}_img`, position: 0, beat: '', current: render(timestamps.at(-1) ?? ''),
      revisions: timestamps.map(render), pending_pick: 0, pending_note: '', pending_note_render: '',
      label_id: null,
    }],
  })
                                                                             
  const groups = [group('scene_a', '2026-01-01'), group('scene_b', '2026-01-02'), group('scene_c', '2026-01-03')]
  const ordered = organise.newestSetFirst(groups)
  assert.deepEqual(ordered.map((g: { scene_id: string }) => g.scene_id), ['scene_c', 'scene_b', 'scene_a'])

                                                                             
                                                                         
  const patched = organise.newestSetFirst([group('scene_a', '2026-01-01'), group('scene_b', '2026-01-02', '2026-03-01'), group('scene_c', '2026-01-03')])
  assert.equal(patched[0].scene_id, 'scene_b')

                                                                                                        
  const withEmpty = organise.newestSetFirst([group('scene_a', '2026-01-01'), group('scene_d')])
  assert.equal(withEmpty.at(-1).scene_id, 'scene_d')
})

test('roster flow keeps all characters when uncommon traits are folded', () => {
  const axes = [
    { key: 'look', label: 'Origin', options: ['A', 'B', 'C'] },
    { key: 'hair_color', label: 'Hair', options: ['Gold', 'Silver'] },
  ]
  const cards = [
    { look: 'A', hair_color: 'Gold' }, { look: 'B', hair_color: 'Silver' },
    { look: 'C', hair_color: '' }, { look: '', hair_color: 'Gold' },
  ]
  const flow = roster.buildFlow(cards, axes, 1)
  assert.equal(flow.total, 4)
  for (const column of flow.columns) {
    assert.equal(column.nodes.reduce((sum: number, item: { count: number }) => sum + item.count, 0), 4)
  }
  assert.equal(flow.links[0].reduce((sum: number, item: { count: number }) => sum + item.count, 0), 4)
})
