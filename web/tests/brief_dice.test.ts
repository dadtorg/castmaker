import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const webRoot = fileURLToPath(new URL('..', import.meta.url))
const result = await build({
  stdin: { contents: "export { fittingLines, rollLine, rollsOpening, climbSpans, composeFree, rememberBrief, rememberedBrief } from './src/catalog/components/plate.tsx'", resolveDir: webRoot, loader: 'ts' },
  bundle: true, write: false, platform: 'node', format: 'cjs', logLevel: 'silent', jsx: 'automatic',
  external: ['react', 'react-dom'], loader: { '.css': 'empty', '.svg': 'empty', '.png': 'empty' },
})
const store = new Map();
(globalThis as any).localStorage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => store.set(k, v), removeItem: (k: string) => store.delete(k) }
const module: { exports: Record<string, any> } = { exports: {} }
new Function('module', 'exports', 'require', result.outputFiles[0]!.text)(module, module.exports, createRequire(import.meta.url))
const { fittingLines, rollLine, rememberBrief, rememberedBrief, rollsOpening, climbSpans, composeFree } = module.exports

const line = (id: string, intensity: number[], extra = {}) => ({ id, text: `text ${id}`, fits: { intensity, ...extra } })
const lines = (...rows: any[]) => ({
  axes: [
    { key: 'look', source: 'outfit.otype', groups: { heavy: ['Plate'], court: ['Silks'] } },
    { key: 'moral', source: 'card.attributes.alignment', groups: { good: ['Lawful good'], evil: ['Lawful evil'] } },
  ],
  lines: rows,
})
const ids = (rows: any[]) => rows.map((row) => row.id).sort()

test('a line must hold the intensity', () => {
  const set = lines(line('a', [1]), line('b', [4]))
  assert.deepEqual(ids(fittingLines(set, { intensity: 4 })), ['b'])
})

test('a line must fit the look and the alignment, and an untagged axis fits all', () => {
  const set = lines(
    line('plate_good', [4], { look: ['heavy'], moral: ['good'] }),
    line('plate_evil', [4], { look: ['heavy'], moral: ['evil'] }),
    line('silks', [4], { look: ['court'] }),
    line('anything', [4]))
  const context = { intensity: 4, otype: 'Plate', attributes: { alignment: 'Lawful evil' } }
  assert.deepEqual(ids(fittingLines(set, context)), ['anything', 'plate_evil'])
})

test('an axis the set has no answer for asks nothing', () => {
  const set = lines(line('good', [2], { moral: ['good'] }), line('silks', [2], { look: ['court'] }))
  assert.deepEqual(ids(fittingLines(set, { intensity: 2 })), ['good', 'silks'])
  assert.deepEqual(ids(fittingLines(set, { intensity: 2, otype: 'Silks', attributes: { alignment: 'Random' } })), ['good', 'silks'])
})

test('when nothing fits the last axis gives way first, and intensity never does', () => {
  const set = lines(line('plate_good', [3], { look: ['heavy'], moral: ['good'] }), line('silks_evil', [3], { look: ['court'], moral: ['evil'] }), line('off_rung', [1]))
  const context = { intensity: 3, otype: 'Plate', attributes: { alignment: 'Lawful evil' } }
  assert.deepEqual(ids(fittingLines(set, context)), ['plate_good'])
  const stranger = lines(line('silks_good', [3], { look: ['court'], moral: ['good'] }), line('off_rung', [1]))
  assert.deepEqual(ids(fittingLines(stranger, context)), ['silks_good'])
})

test('the dice never rolls the line on screen', () => {
  const set = lines(line('a', [1]), line('b', [1]), line('c', [1]))
  for (let i = 0; i < 50; i++) assert.notEqual(rollLine(set, { intensity: 1 }, 'text b'), 'text b')
})

test('the dice goes through every fitting line before it repeats one', () => {
  const set = lines(line('a', [1]), line('b', [1]), line('c', [1]), line('d', [1]))
  const round = new Set()
  for (let i = 0; i < 4; i++) round.add(rollLine(set, { intensity: 1 }, ''))
  assert.equal(round.size, 4)
  assert.ok(round.has(rollLine(set, { intensity: 1 }, '')))
})

test('the dice survives one line or none', () => {
  const one = lines(line('only', [1]))
  assert.equal(rollLine(one, { intensity: 1 }, 'text only'), 'text only')
  assert.equal(rollLine(lines(), { intensity: 1 }, ''), '')
})

test('a brief is remembered per setting and keeps the short form\'s dials', () => {
  store.set('castden.newset.alpha', JSON.stringify({ aspect: '3:4', count: 8, intensity: 2, brief: 'old' }))
  rememberBrief('alpha', 'new words')
  assert.equal(rememberedBrief('alpha'), 'new words')
  assert.equal(rememberedBrief('beta'), '')
  assert.deepEqual(JSON.parse(store.get('castden.newset.alpha')), { aspect: '3:4', count: 8, intensity: 2, brief: 'new words' })
})

test('a broken stored value reads as empty', () => {
  store.set('castden.newset.gamma', '{half')
  assert.equal(rememberedBrief('gamma'), '')
  rememberBrief('gamma', 'fresh')
  assert.equal(rememberedBrief('gamma'), 'fresh')
})

test('a chosen place rolls only placeless lines, and no place never rolls them', () => {
  const set = lines(line('placed', [2]), { ...line('open', [2]), placeless: true })
  assert.deepEqual(ids(fittingLines(set, { intensity: 2, place: true })), ['open'])
  assert.deepEqual(ids(fittingLines(set, { intensity: 2 })), ['placed'])
  assert.deepEqual(ids(fittingLines(lines(line('placed', [2])), { intensity: 2, place: true })), ['placed'])
})

test('an opening roll gives the opening alone and never a directed line', () => {
  const pool = { moments: ['m0', 'm1', 'm2', 'm3', 'm4', 'm5', 'm6', 'm7'], close: ['c0', 'c1', 'c2'], end: ['e0', 'e1'] }
  const set = lines(line('short', [4]), { ...line('pool', [4]), pool }, line('directed', [4], { frames: [8] }))
  assert.deepEqual(ids(fittingLines(set, { intensity: 4, frames: 8, opening: true })), ['pool'])
  assert.equal(rollLine(set, { intensity: 4, frames: 8, opening: true }, ''), 'text pool')
  const plain = lines(line('short', [4]), line('directed', [4], { frames: [8] }))
  assert.deepEqual(ids(fittingLines(plain, { intensity: 4, frames: 8, opening: true })), ['short'])
  assert.deepEqual(ids(fittingLines(plain, { intensity: 4, frames: 8 })), ['directed'])
  assert.match(rollLine(set, { intensity: 4, frames: 8 }, ''), /^text (pool|directed)/)
})

test('a frame shape the moments were not written for rolls the opening alone', () => {
  const pool = { moments: ['m0', 'm1', 'm2', 'm3', 'm4', 'm5', 'm6', 'm7'], close: ['c0', 'c1', 'c2'], end: ['e0', 'e1'] }
  const rows = [line('short', [4]), { ...line('pool', [4]), pool }, line('directed', [4], { frames: [8] })]
  const tall = { ...lines(...rows), moments_ratios: ['9:16'] }
  assert.deepEqual(ids(fittingLines(tall, { intensity: 4, frames: 8, aspect: '9:16' })), ['directed', 'pool'])
  assert.deepEqual(ids(fittingLines(tall, { intensity: 4, frames: 8, aspect: '16:9' })), ['pool'])
  const poolOnly = { ...lines({ ...line('pool', [4]), pool }), moments_ratios: ['9:16'] }
  assert.equal(rollLine(poolOnly, { intensity: 4, frames: 8, aspect: '9:16' }, '').split('\n').length, 9)
  assert.equal(rollLine(poolOnly, { intensity: 4, frames: 8, aspect: '16:9' }, ''), 'text pool')
  assert.equal(rollsOpening(tall, { intensity: 4, aspect: '16:9' }), true)
  assert.equal(rollsOpening(tall, { intensity: 4, aspect: '9:16' }), false)
  assert.equal(rollsOpening(tall, { intensity: 4 }), false)
  assert.equal(rollsOpening(lines(...rows), { intensity: 4, aspect: '16:9' }), false)
})

test('an opening roll gives a line\'s More freedom text, its climb on the set\'s frames', () => {
  assert.deepEqual(climbSpans(12), [[1, 4, 0], [5, 8, 1], [9, 11, 2], [12, 12, 3]])
  assert.deepEqual(climbSpans(10), [[1, 3, 0], [4, 6, 1], [7, 9, 2], [10, 10, 3]])
  assert.deepEqual(climbSpans(6), [[1, 2, 0], [3, 4, 1], [5, 5, 2], [6, 6, 3]])
  assert.deepEqual(climbSpans(3), [[1, 1, 0], [2, 2, 2], [3, 3, 3]])
  assert.deepEqual(climbSpans(1), [[1, 1, 3]])
  const pool = { moments: ['m0', 'm1', 'm2', 'm3', 'm4', 'm5', 'm6', 'm7'], close: ['c0', 'c1', 'c2'], end: ['e0', 'e1'] }
  const free = { text: 'Free text.', climb: ['a', 'b', 'c', 'd'] }
  const set = lines({ ...line('pool', [4]), pool, free })
  assert.equal(rollLine(set, { intensity: 4, frames: 12, opening: true }, ''),
    'Free text.\nFrames 1 to 4: a\nFrames 5 to 8: b\nFrames 9 to 11: c\nFrame 12: d')
  assert.equal(rollLine(set, { intensity: 4, frames: 6, opening: true }, ''),
    'Free text.\nFrames 1 to 2: a\nFrames 3 to 4: b\nFrame 5: c\nFrame 6: d')
  assert.equal(rollLine(set, { intensity: 4, frames: 8 }, '').split('\n')[0], 'text pool')
  assert.equal(composeFree(line('bare', [4]), 12), 'text bare')
})
