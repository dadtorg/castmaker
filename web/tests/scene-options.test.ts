import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'

                                                                                         
                                                                                        
                                                                                          
const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castden-scene-options-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))
const outfile = join(bundleRoot, 'types.cjs')
await build({
  entryPoints: [join(webRoot, 'src/catalog/types.ts')], outfile, bundle: true, platform: 'node', format: 'cjs',
  logLevel: 'silent',
})
const { sceneHiddenOffDefault, sceneHasTypedSetting, locationIsAuthored, PLACEHOLDER_LOCATION_NAME, castLookId, castEntry } =
  createRequire(import.meta.url)(outfile)
const read = (file: string) => readFileSync(join(webRoot, file), 'utf8')

const SCHEMA = { expression_cards: { type: 'boolean', label: 'x' } }
const fresh = () => ({
  writer_model: '', recipe_id: '', style: 'Editorial',
  direction: '', progression: '',
  locations: [{ id: 'l1', name: PLACEHOLDER_LOCATION_NAME, description: '' }],
  attributes: {}, package_status: { state: 'current', compatible: true },
})

test('a fresh set opens with the fold shut', () => {
  assert.equal(sceneHiddenOffDefault(fresh(), SCHEMA), false)
  assert.equal(sceneHiddenOffDefault(null, SCHEMA), false)
  assert.equal(sceneHiddenOffDefault(undefined, SCHEMA), false)
})

test('every hidden value that is off its default opens the fold', () => {
  const off = (patch: Record<string, unknown>) => sceneHiddenOffDefault({ ...fresh(), ...patch }, SCHEMA)
  assert.equal(off({ writer_model: 'local:some-model' }), true)
  assert.equal(off({ recipe_id: 'rpg-wide' }), true)
  assert.equal(off({ style: 'Custom' }), true)
  assert.equal(off({ attributes: { expression_cards: true } }), true)
  assert.equal(off({ package_status: { state: 'changed', compatible: false } }), true)
})

test('a written place does not open the fold or light the dot', () => {
  const off = (locations: { name: string; description: string }[]) => sceneHiddenOffDefault({ ...fresh(), locations }, SCHEMA)
  assert.equal(off([{ name: 'Concrete rooftop', description: '' }]), false)
  assert.equal(off([{ name: PLACEHOLDER_LOCATION_NAME, description: 'Bare plaster' }]), false)
})

test('an attribute at its default, or switched off, keeps the fold shut', () => {
  const off = (attributes: Record<string, unknown>, schema: Record<string, unknown> = SCHEMA) =>
    sceneHiddenOffDefault({ ...fresh(), attributes }, schema)
  assert.equal(off({ expression_cards: false }), false)
  assert.equal(off({ mood: 'calm' }, { mood: { type: 'string', label: 'm', default: 'calm' } }), false)
  assert.equal(off({ mood: 'tense' }, { mood: { type: 'string', label: 'm', default: 'calm' } }), true)
  assert.equal(
    sceneHiddenOffDefault({ ...fresh(), attributes: { mood: 'calm' },
      attribute_schema: { mood: { type: 'string', label: 'm', default: 'calm' } } }, {}),
    false,
  )
})

test('the REWRITE row is offered only when the set holds a place, an arc or a mood', () => {
  assert.equal(sceneHasTypedSetting(fresh()), false)
  assert.equal(sceneHasTypedSetting({ ...fresh(), direction: '  ' }), false)
  assert.equal(sceneHasTypedSetting({ ...fresh(), direction: 'A rooftop at dusk' }), true)
  assert.equal(sceneHasTypedSetting({ ...fresh(), progression: 'Slow, then still' }), true)
  assert.equal(sceneHasTypedSetting({ ...fresh(), locations: [{ name: 'Lighthouse stair', description: '' }] }), true)
  assert.equal(sceneHasTypedSetting({ ...fresh(), locations: [] }), false)
})

test('a place is authored by either half, and the seeder name is not', () => {
  assert.equal(locationIsAuthored({ name: '', description: '' }), false)
  assert.equal(locationIsAuthored({ name: PLACEHOLDER_LOCATION_NAME, description: '' }), false)
  assert.equal(locationIsAuthored({ name: ' New location ', description: '' }), false)
  assert.equal(locationIsAuthored({ name: '', description: 'Surfaces and light' }), true)
})

test('the placeholder name matches the engine constant', () => {
  const rules = readFileSync(join(webRoot, '..', 'engine/core/services/prompt_rules.py'), 'utf8')
  const match = /^PLACEHOLDER_LOCATION_NAME = ["']([^"']*)["']/m.exec(rules)
  assert.ok(match, 'the engine constant is gone')
  assert.equal(PLACEHOLDER_LOCATION_NAME, match[1])
})

test('the drawer keeps its hooks above the early return and carries no planner', () => {
  const src = read('src/catalog/components/SceneDrawer.tsx')
  const ret = src.search(/if \(!scene \|\| !vocab\)\s*return null/)
  assert.ok(ret > 0)
  const before = src.slice(0, ret)
  const after = src.slice(ret, src.indexOf('\n}\n', ret))
  for (const hook of ['useState', 'useEffect', 'useMemo', 'useStarting', 'useSceneDetail']) {
    assert.equal(new RegExp(`\\b${hook}\\(`).test(after), false, `${hook} is called below the early return`)
  }
  assert.ok(/useEffect\(/.test(before) && /useState<boolean>\(readMore\)/.test(before))
  for (const gone of ['EditorialPlanner', 'buildLocalSet', 'planningLocal', 'draft-preview']) {
    assert.equal(src.includes(gone), false, `${gone} is still in the drawer`)
  }
})

test('the image drawer no longer audits prompts against an engine-wide law', () => {
  const src = read('src/catalog/components/ImageDrawer.tsx')
  assert.equal(src.includes('PromptAudit'), false)
  assert.equal(src.includes('promptIntelligence'), false)
})

test('the default look is the card\'s own, and null for a card that has none', () => {
  assert.equal(castLookId({ default_look_id: 'out_a' }), 'out_a')
  assert.equal(castLookId({ default_look_id: null }), null)
  assert.equal(castLookId({}), null, 'a setting that declares no looks serves no key')
  assert.equal(castLookId(undefined), null)
  assert.equal(castLookId(null), null)
})

test('a card is cast with its default look, or none, through the one entry all three ways use', () => {
  assert.deepEqual(castEntry({ id: 'card_a', default_look_id: 'out_a' }), { card_id: 'card_a', outfit_id: 'out_a' })
  assert.deepEqual(castEntry({ id: 'card_b', default_look_id: null }), { card_id: 'card_b', outfit_id: null })
  assert.deepEqual(castEntry({ id: 'card_c' }), { card_id: 'card_c', outfit_id: null },
    'a setting that declares no looks casts with no look, as before')
})

test('NEW SET, the board prefill and the drawer add all cast through that entry', () => {
  const view = read('src/catalog/components/CardView.tsx')
  assert.match(view, /cast: \[castEntry\(card\)\]/)
  const board = read('src/catalog/components/ScenesBoard.tsx')
  assert.match(board, /card \? castEntry\(card\) : \{ card_id, outfit_id: null \}/)
  const drawer = read('src/catalog/components/SceneDrawer.tsx')
  assert.match(drawer, /\[\.\.\.currentCast, castEntry\(card\)\]/)
  for (const source of [view, board, drawer]) {
    assert.ok(!/outfit_id: null \}\]\s*\n\s*\}\)/.test(source), 'no cast path hard-codes a null outfit')
  }
})

test('the New dialog prints the looks only when the setting serves a count', () => {
  const dialog = read('src/catalog/components/NewCardDialog.tsx')
  assert.match(dialog, /const looksNote = looks && looks\.count > 0 \? looks\.note \?\? '' : ''/)
  assert.match(dialog, /\{looksNote && <div style=\{label\(8, 0\.5\)\}>\{looksNote\}<\/div>\}/)
})
