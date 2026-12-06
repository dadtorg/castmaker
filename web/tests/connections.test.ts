import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

import { cardsFor } from '../src/onboard/cards.ts'
import { connectionLines } from '../src/onboard/connections.ts'
import { everyStageDone } from '../src/onboard/earned.ts'
import type { Action, Check, Field, Ladder, PodState, Stage } from '../src/onboard/wire.ts'

function action(id: string): Action {
  return { id, label: id, kind: 'probe', danger: false, enabled: true, disabled_reason: '' }
}

function field(name: string, value = ''): Field {
  return { name, label: name, control: 'text', secret: false, value, state: 'set', placeholder: '', options: [], optional: false, shadowed: [] }
}

function stage(id: string, over: Partial<Stage> = {}): Stage {
  return {
    id, n: 1, label: id.toUpperCase(), question: id, state: 'done', headline: '', checks: [], fields: [],
    actions: [action('recheck')], modes: [], mode: '', blocked_by: '', resettable: false, ...over,
  }
}

function ladder(mode: 'rented' | 'local', over: Partial<Ladder> = {}): Ladder {
  return {
    stages: [
      stage('machine'),
      stage('renderer', { mode, fields: [field('COMFY_URL', 'http://comfy.example.test:8188'), field('CIVITAI_TOKEN'), field('RUNPOD_API_KEY')],
        actions: mode === 'local' ? [action('recheck'), action('probe_renderer')] : [action('recheck'), action('keep_pod')] }),
      stage('writer', { actions: [action('recheck'), action('probe_writer')] }),
      stage('stocked'),
      stage('first'),
    ],
    current: 'first', complete: true, config_read_only: false, config_host: '', writer_tested: true,
    version: '1', simulating: false, ...over,
  }
}

const READ_ONLY_CHECKS = (() => {
  const routes = readFileSync(new URL('../../server/routes.py', import.meta.url), 'utf8')
  const found = /^CHECKS = \(([^)]*)\)/m.exec(routes)
  if (found === null) throw new Error('the server lists the checks setup may ask for')
  return found[1]!.split(',').map((one) => one.trim().replace(/^"|"$/g, '')).filter(Boolean)
})()

function recorder(answer: Record<string, unknown> = { ok: true }) {
  const asked: string[] = []
  return {
    asked,
    ask: {
      preflight: async (what: string): Promise<Check[]> => {
        asked.push(`check:${what}`)
        return [{ id: `renderer.${what}`, label: what, severity: 'ok', value: 'fine', fix: '', detail: '' }]
      },
      probe: async (one: Action) => {
        asked.push(`probe:${one.id}`)
        return answer
      },
    },
  }
}

const VOLUME = { id: 'vol1', size_gb: 75, data_center: 'EU-RO-1', monthly_usd: 5.25 }
const machine = { volume: VOLUME } as unknown as PodState

test('Connections is offered only once every stage is done and the writer answered its test', () => {
  assert.equal(everyStageDone(ladder('rented')), true)
  assert.equal(everyStageDone(ladder('rented', { complete: false })), false)
  assert.equal(everyStageDone(ladder('rented', { writer_tested: false })), false)
  const noWriter = ladder('local')
  noWriter.stages = noWriter.stages.filter((one) => one.id !== 'writer')
  assert.equal(everyStageDone({ ...noWriter, writer_tested: false }), true)
})

test('A rented setup reviews the writer, renderer, disk and keys, and Change opens the right step', () => {
  const l = ladder('rented')
  const cards = cardsFor(l)
  const lines = connectionLines(l, cards, machine, recorder().ask)
  assert.deepEqual(lines.map((one) => one.id), ['writer', 'renderer', 'disk', 'keys'])
  const opens = Object.fromEntries(lines.map((one) => [one.id, cards[one.change]?.id]))
  assert.deepEqual(opens, { writer: 'writer.key', renderer: 'renderer.choose', disk: 'renderer.setup', keys: 'renderer.civitai' })
  assert.equal(lines.find((one) => one.id === 'disk')?.value, '75 GB · EU-RO-1 · $5.25 a month')
  assert.match(lines.find((one) => one.id === 'renderer')!.value, /RunPod/)
})

test('Every Check only reads or tests: none of them starts a machine', async () => {
  const l = ladder('rented')
  const { asked, ask } = recorder()
  const lines = connectionLines(l, cardsFor(l), machine, ask)
  for (const line of lines) {
    const rows = await line.check()
    assert.ok(rows.length > 0, `${line.id} reports what it found`)
  }
  assert.deepEqual(asked, ['probe:probe_writer', 'check:machine', 'check:disk', 'check:runpod', 'check:downloads'])
  for (const one of asked) {
    const [kind, name] = one.split(':')
    if (kind === 'check') assert.ok(READ_ONLY_CHECKS.includes(name!), `${name} is one of the server's read-only checks`)
    else assert.match(name!, /^probe_/)
  }
})

test('A writer that fails its test says why on its line', async () => {
  const l = ladder('rented')
  const lines = connectionLines(l, cardsFor(l), machine, recorder({ ok: false, error: 'The key was refused.' }).ask)
  const rows = await lines.find((one) => one.id === 'writer')!.check()
  assert.deepEqual(rows.map((one) => [one.severity, one.value]), [['fail', 'The key was refused.']])
})

test('A local ComfyUI is reviewed by its address and tested by its own probe, with no disk or keys', async () => {
  const l = ladder('local')
  const { asked, ask } = recorder()
  const lines = connectionLines(l, cardsFor(l), null, ask)
  assert.deepEqual(lines.map((one) => one.id), ['writer', 'renderer'])
  assert.equal(lines[1]!.value, 'Your ComfyUI at http://comfy.example.test:8188.')
  await lines[1]!.check()
  assert.deepEqual(asked, ['probe:probe_renderer'])
})
