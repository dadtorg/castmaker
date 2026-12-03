                                                                                                   
  
                                                                               
                                                                               
                                                       
   
import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'
import type * as Workshop from '../src/catalog/workshop'

const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castden-workshop-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))
const outfile = join(bundleRoot, 'workshop.cjs')
await build({
  entryPoints: [join(webRoot, 'src/catalog/workshop.ts')], outfile, bundle: true, platform: 'node', format: 'cjs',
  logLevel: 'silent', loader: { '.json': 'json' },
})
const w = createRequire(import.meta.url)(outfile) as typeof Workshop

const stack = (over: Partial<Workshop.Stack> = {}): Workshop.Stack => ({
  recipe_id: 'base-wide', base_recipe_id: 'base', steps: 8, cfg: 1, sampler: 'euler', scheduler: 'simple',
  engine: 'ksampler', model: 'models/main.safetensors',
  loras: [['a.safetensors', 0.8], ['b.safetensors', 0.4]], ...over,
})

test('a column renders the base with its change applied, in the stack\'s own order', () => {
  const out = w.applyChange(stack(), {
    steps: 12, loras: { remove: ['b.safetensors'], set: [['c.safetensors', 0.5], ['a.safetensors', 0.2]] },
  })
  assert.deepEqual(out.loras, [['a.safetensors', 0.2], ['c.safetensors', 0.5]])
  assert.equal(out.steps, 12)
  assert.equal(out.cfg, 1)
})

test('the change an edited stack is names only what differs', () => {
  const base = stack()
  const edited = w.applyChange(base, { cfg: 1.5, loras: { remove: ['a.safetensors'], set: [['d.safetensors', 0.3]] } })
  assert.deepEqual(w.changeOf(base, edited), {
    cfg: 1.5, loras: { remove: ['a.safetensors'], set: [['d.safetensors', 0.3]] },
  })
  assert.deepEqual(w.changeOf(base, base), {})
  assert.ok(w.isEmpty({}))
})

test('a file keeps its short name without folder or extension', () => {
  assert.equal(w.shortName('loras/style/warm.safetensors'), 'warm')
  assert.equal(w.shortName('plain'), 'plain')
})

const column = (key: string, change: Workshop.Change): Workshop.Column => ({ key, label: key, change, recipe_id: `grid-${key}` })
const gridOf = (columns: Workshop.Column[], rows = 1): Workshop.Grid => ({
  id: 'wsg_1', genre: 'g', kind: 'set', scene_id: 's', title: 'T', set_title: 'T', set_no: 1,
  rows: Array.from({ length: rows }, (_, i) => ({
    image_id: `i${i}`, position: i, render_id: null, file_path: null, width: null, height: null,
    frozen: true, current: true, stack: stack(),
  })),
  removed_rows: [], columns, base: stack(), next_key: 'c9', cells: [],
})

test('a one-frame grid whose columns vary two settings is a matrix, the longer axis across', () => {
  const columns = [
    column('c1', { steps: 8, cfg: 1 }), column('c2', { steps: 12, cfg: 1 }), column('c3', { steps: 16, cfg: 1 }),
    column('c4', { steps: 8, cfg: 2 }), column('c5', { steps: 12, cfg: 2 }), column('c6', { steps: 16, cfg: 2 }),
  ]
  const matrix = w.matrixOf(gridOf(columns))
  assert.ok(matrix)
  assert.equal(matrix.x.name, 'steps')
  assert.equal(matrix.y.name, 'CFG')
  assert.deepEqual(matrix.x.values, [8, 12, 16])
  assert.deepEqual(matrix.y.values, [1, 2])
  assert.deepEqual(matrix.at.map((line) => line.map((c) => c?.key)), [['c1', 'c2', 'c3'], ['c4', 'c5', 'c6']])
})

test('a grid is no matrix when it holds more than one frame, varies one setting, or repeats a pair', () => {
  const two = [column('c1', { steps: 8 }), column('c2', { steps: 12 })]
  assert.equal(w.matrixOf(gridOf(two)), null)
  const pairs = [column('c1', { steps: 8, cfg: 1 }), column('c2', { steps: 12, cfg: 2 })]
  assert.ok(w.matrixOf(gridOf(pairs)))
  assert.equal(w.matrixOf(gridOf(pairs, 2)), null)
  const repeated = [column('c1', { steps: 8, cfg: 1 }), column('c2', { steps: 8, cfg: 1 }), column('c3', { steps: 12, cfg: 2 })]
  assert.equal(w.matrixOf(gridOf(repeated)), null)
})

test('a LoRA absent from a column reads as weight 0 on its axis', () => {
  const columns = [
    column('c1', { loras: { remove: ['b.safetensors'] }, steps: 8 }), column('c2', { steps: 8 }),
    column('c3', { loras: { remove: ['b.safetensors'] }, steps: 12 }), column('c4', { steps: 12 }),
  ]
  const matrix = w.matrixOf(gridOf(columns))
  assert.ok(matrix)
  const lora = [matrix.x, matrix.y].find((axis) => axis.name === 'b')
  assert.deepEqual(lora?.values, [0, 0.4])
})

test('matrix values parse to numbers or sampler names and refuse what a setting cannot take', () => {
  const steps: Workshop.MatrixSetting = { kind: 'steps' }
  const lora: Workshop.MatrixSetting = { kind: 'lora', file: 'a.safetensors' }
  const sampler: Workshop.MatrixSetting = { kind: 'sampler' }
  assert.deepEqual(w.parseValues(steps, '8, 12, 8'), [8, 12])
  assert.equal(w.parseValues(steps, '8, 12.5'), null)
  assert.equal(w.parseValues(steps, '0'), null)
  assert.deepEqual(w.parseValues(lora, '0, 0.4'), [0, 0.4])
  assert.equal(w.parseValues(lora, '-1, 0.4'), null)
  assert.deepEqual(w.parseValues(sampler, 'euler, dpmpp_2m'), ['euler', 'dpmpp_2m'])
  assert.equal(w.parseValues(sampler, ' , '), null)
})

test('a LoRA set to 0 leaves the stack and any other value puts it last', () => {
  const lora: Workshop.MatrixSetting = { kind: 'lora', file: 'a.safetensors' }
  assert.deepEqual(w.withSetting(stack(), lora, 0).loras, [['b.safetensors', 0.4]])
  assert.deepEqual(w.withSetting(stack(), lora, 1).loras, [['b.safetensors', 0.4], ['a.safetensors', 1]])
  assert.equal(w.withSetting(stack(), { kind: 'cfg' }, '2').cfg, 2)
  assert.equal(w.withSetting(stack(), { kind: 'sampler' }, 'dpmpp_2m').sampler, 'dpmpp_2m')
})

test('a column\'s time is the mean of its finished frames, and renderer seconds win over waited seconds', () => {
  const grid = gridOf([column('c1', {})], 2)
  grid.rows[0]!.timing = { execute_seconds: 10 }
  grid.rows[1]!.timing = { execute_seconds: 20 }
  assert.deepEqual(w.columnStats(grid, w.SITE), { seconds: 15, cost: null, wall: true })
  grid.cells = [
    { image_id: 'i0', column_key: 'c1', starred: false, discarded: false, state: 'done', file_path: 'a', width: 1, height: 1,
      error: null, timing: { render_seconds: 4, cost: 0.002 } },
    { image_id: 'i1', column_key: 'c1', starred: false, discarded: false, state: 'done', file_path: 'b', width: 1, height: 1,
      error: null, timing: { render_seconds: 6, cost: 0.004 } },
    { image_id: 'i1', column_key: 'c2', starred: false, discarded: false, state: 'queued', file_path: null, width: null, height: null,
      error: null },
  ]
  const stats = w.columnStats(grid, 'c1')
  assert.equal(stats.seconds, 5)
  assert.ok(Math.abs((stats.cost ?? 0) - 0.003) < 1e-9)
  assert.equal(stats.wall, false)
  assert.deepEqual(w.columnStats(grid, 'c2'), { seconds: null, cost: null, wall: false })
})
