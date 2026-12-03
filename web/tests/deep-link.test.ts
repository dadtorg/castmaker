import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'
import type * as UrlState from '../src/catalog/urlState'
import type { UrlView } from '../src/catalog/urlState'

                                                                                        
                                                                                       
const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castden-deep-link-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))
const outfile = join(bundleRoot, 'urlState.cjs')
await build({
  entryPoints: [join(webRoot, 'src/catalog/urlState.ts')], outfile, bundle: true, platform: 'node', format: 'cjs',
  logLevel: 'silent',
})
const u = createRequire(import.meta.url)(outfile) as typeof UrlState

test('an IMG number is one to three digits and never an image id', () => {
  for (const n of ['1', '03', '10', '64', '120']) assert.equal(u.isShotNumber(n), true, n)
  for (const n of ['', '1000', 'img_0123456789ab', '3a', ' 3', '#3']) assert.equal(u.isShotNumber(n), false, n)
})

test('a review link to a shot in the viewer reads and writes back unchanged', () => {
  const view = u.readHash('#/rpg/scenes/100536?view=3')
  assert.equal(view.page, 'scenes')
  assert.equal(view.setViewId, '100536')
  assert.equal(view.viewShot, '3')
  assert.equal(view.imageDrawerId, null)
  assert.equal(u.formatHash(view), '#/rpg/scenes/100536?view=3')
})

test('a review link to a shot drawer by IMG number reads and writes back unchanged', () => {
  const view = u.readHash('#/rpg/scenes/100536?img=3')
  assert.equal(view.imageDrawerId, '3')
  assert.equal(view.viewShot, null)
  assert.equal(u.formatHash(view), '#/rpg/scenes/100536?img=3')
})

test('view only means something on an open set', () => {
  assert.equal(u.readHash('#/rpg/scenes?view=3').viewShot, null)
  assert.equal(u.readHash('#/rpg/cards/card_x?view=3').viewShot, null)
  assert.equal(u.readHash('#/rpg/gallery?view=3').viewShot, null)
})

test('swapping an IMG number for its shot id replaces the entry, so Back cannot land on it', () => {
  const bar = u.readHash('#/rpg/scenes/sc_0123456789ab?img=3')
  assert.equal(u.historyWrite(bar, { ...bar, imageDrawerId: 'img_0123456789ab' }, false), 'replace')
  assert.equal(u.historyWrite(bar, { ...bar, imageDrawerId: null }, false), 'replace')
  const both = u.readHash('#/rpg/scenes/100536?img=3')
  assert.equal(u.historyWrite(both, { ...both, setViewId: 'sc_0123456789ab', imageDrawerId: 'img_0123456789ab' }, false), 'replace')
  const opened = u.readHash('#/rpg/scenes/sc_0123456789ab?img=img_aaaaaaaaaaaa')
  assert.equal(u.historyWrite(opened, { ...opened, imageDrawerId: 'img_bbbbbbbbbbbb' }, false), 'push')
})

test('consuming the one-shot view request replaces the entry', () => {
  const bar = u.readHash('#/rpg/scenes/sc_0123456789ab?view=3')
  assert.equal(u.historyWrite(bar, { ...bar, viewShot: null }, false), 'replace')
})

test('a view request that falls back to the drawer replaces its entry, so Back cannot loop on it', () => {
  const bar = u.readHash('#/rpg/scenes/sc_0123456789ab?view=3')
  assert.equal(u.historyWrite(bar, { ...bar, viewShot: null, imageDrawerId: 'img_0123456789ab' }, false), 'replace')
  assert.equal(u.historyWrite(bar, { ...bar, viewShot: null, setViewId: 'sc_bbbbbbbbbbbb' }, false), 'push')
})

test('view is only written for an open set, matching what the reader accepts', () => {
  const board = { ...u.readHash('#/rpg/scenes'), viewShot: '3' }
  assert.equal(u.formatHash(board), '#/rpg/scenes')
  const cards = { ...u.readHash('#/rpg/cards/card_x'), viewShot: '3' }
  assert.equal(u.formatHash(cards), '#/rpg/cards/card_x')
})

test('a link may name the shot by its image id, which never drifts when shots are deleted', () => {
  const view = u.readHash('#/rpg/scenes/100536?view=img_0123456789ab')
  assert.equal(view.viewShot, 'img_0123456789ab')
  assert.equal(u.isShotNumber(view.viewShot), false)
  assert.equal(u.formatHash(view), '#/rpg/scenes/100536?view=img_0123456789ab')
})

test('the board search takes a whole set number, with or without a leading #', () => {
  assert.equal(u.parseSetNumber('100150'), 100150)
  assert.equal(u.parseSetNumber('#100150'), 100150)
  assert.equal(u.parseSetNumber('  #100150 '), 100150)
  assert.equal(u.parseSetNumber('1001'), 1001)
  assert.equal(u.parseSetNumber('10015a'), null)
  assert.equal(u.parseSetNumber('# 100150'), null)
  assert.equal(u.parseSetNumber('velvet 100150'), null)
  assert.equal(u.parseSetNumber(''), null)
})

test('only six digits in the address bar read as a set number, never a scene id', () => {
  assert.equal(u.isSetNumberSegment('100150'), true)
  assert.equal(u.isSetNumberSegment('10015'), false)
  assert.equal(u.isSetNumberSegment('1001500'), false)
  assert.equal(u.isSetNumberSegment('sc_0123456789ab'), false)
  const view = u.readHash('#/rpg/scenes/100150')
  assert.equal(view.setViewId, '100150')
  assert.equal(u.formatHash(view), '#/rpg/scenes/100150')
  assert.equal(u.formatHash({ ...view, setViewId: 'sc_0123456789ab' }), '#/rpg/scenes/sc_0123456789ab')
})

const scenes = [
  { id: 'scene_aaaaaaaaaaaa', set_no: 100150 },
  { id: 'scene_bbbbbbbbbbbb', set_no: 100151 },
]

test('a set number resolves to the scene id, an unknown number to the board, an id is left alone', () => {
  assert.equal(u.resolveSetSegment('100150', scenes), 'scene_aaaaaaaaaaaa')
  assert.equal(u.resolveSetSegment('100151', scenes), 'scene_bbbbbbbbbbbb')
  assert.equal(u.resolveSetSegment('999999', scenes), null)
  assert.equal(u.resolveSetSegment('scene_aaaaaaaaaaaa', scenes), 'scene_aaaaaaaaaaaa')
  assert.equal(u.resolveSetSegment('100150', []), null)
})

test('a typed set number is REPLACED in history, never pushed, and Back is not trapped', () => {
                                                                                 
  const history = [u.formatHash(u.readHash('#/rpg/scenes'))]
  const writer = (view: UrlView, wasFirst = false) => {
    const next = u.formatHash(view)
    const last = history[history.length - 1]!
    if (next === last) return
    if (u.historyWrite(u.readHash(last), view, wasFirst) === 'replace') history[history.length - 1] = next
    else history.push(next)
  }
  history.push('#/rpg/scenes/100150')
  let view = u.readHash(history[history.length - 1]!)
  writer(view)
  assert.deepEqual(history, ['#/rpg/scenes', '#/rpg/scenes/100150'])
  view = { ...view, setViewId: u.resolveSetSegment(view.setViewId!, scenes) }
  writer(view)
  assert.deepEqual(history, ['#/rpg/scenes', '#/rpg/scenes/scene_aaaaaaaaaaaa'])
})

test('an unknown typed number falls back to the board by replacing', () => {
  const bar = u.readHash('#/rpg/scenes/999999')
  const view = { ...bar, setViewId: u.resolveSetSegment(bar.setViewId!, scenes) }
  assert.equal(view.setViewId, null)
  assert.equal(u.historyWrite(bar, view, false), 'replace')
})

test('real navigation still pushes, and narrowing and a trailing slash still replace', () => {
  const board = u.readHash('#/rpg/scenes')
  const set = u.readHash('#/rpg/scenes/scene_aaaaaaaaaaaa')
  assert.equal(u.historyWrite(board, set, false), 'push')
  assert.equal(u.historyWrite(set, board, false), 'push')
  assert.equal(u.historyWrite(u.readHash('#/rpg/scenes/'), board, false), 'replace')
  assert.equal(u.historyWrite(board, { ...board, sceneCast: ['c_1'] }, false), 'replace')
  assert.equal(u.historyWrite(board, set, true), 'replace')
  const num = u.readHash('#/rpg/scenes/100150')
  assert.equal(u.historyWrite(num, { ...set, page: 'cards' }, false), 'push')
})
