import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'

                                                                                          
                                                                                
const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castden-look-colour-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))
const outfile = join(bundleRoot, 'OutfitDrawer.cjs')
await build({
  entryPoints: [join(webRoot, 'src/catalog/components/OutfitDrawer.tsx')], outfile, bundle: true,
  platform: 'node', format: 'cjs', logLevel: 'silent', jsx: 'automatic',
  plugins: [{ name: 'fake-neighbours', setup(builder) {
    builder.onResolve({ filter: /^\.\.?\/(api|escapeLayers|i18n|store|bits|DropIn|AttributeFields|plate)$/ },
      args => ({ path: args.path, namespace: 'fake' }))
    builder.onLoad({ filter: /.*/, namespace: 'fake' }, args => ({
      contents: args.path.endsWith('/i18n')
        ? 'export const t = (key, vars) => vars ? key + JSON.stringify(vars) : key'
        : 'module.exports = new Proxy({}, { get: (_, key) => (key === "__esModule" ? true : () => null) })',
      loader: 'js' }))
  } }],
})
const { lookColourPatch, lookColourShown, lookColourSetsPieces } = createRequire(import.meta.url)(outfile)

const PIECES = [
  { garment: 'wool sweater', color: 'White' },
  { garment: 'a-line skirt', color: 'Black' },
  { garment: 'velvet ribbon', color: 'Black', material: 'Velvet' },
]
const PIECE_COLOURS = ['Black', 'White', 'Fuchsia', 'Silver']

test('with pieces listed, a look colour is one patch that colours every piece', () => {
  const patch = lookColourPatch('Black', PIECES, PIECE_COLOURS, true)
  assert.deepEqual(Object.keys(patch).sort(), ['color', 'pieces'])
  assert.equal(patch.color, 'Black')
  assert.deepEqual(patch.pieces, [
    { garment: 'wool sweater', color: 'Black' },
    { garment: 'a-line skirt', color: 'Black' },
    { garment: 'velvet ribbon', color: 'Black', material: 'Velvet' },
  ], 'every piece takes the colour and keeps its own material')
  assert.equal(PIECES[0]!.color, 'White', 'the pieces handed in are never mutated')
})

test('a scheme or an empty colour is saved on the look alone', () => {
  assert.deepEqual(lookColourPatch('Multicolour', PIECES, PIECE_COLOURS, true), { color: 'Multicolour' })
  assert.deepEqual(lookColourPatch('Metallic', PIECES, PIECE_COLOURS, true), { color: 'Metallic' })
  assert.deepEqual(lookColourPatch('', PIECES, PIECE_COLOURS, true), { color: '' })
})

test('a look with no pieces, or a setting that does not declare it, sends the colour alone', () => {
  assert.deepEqual(lookColourPatch('Black', [], PIECE_COLOURS, true), { color: 'Black' })
  assert.deepEqual(lookColourPatch('Black', PIECES, PIECE_COLOURS, false), { color: 'Black' })
})

test('a look whose pieces do not all wear the look colour shows no colour, so any pick fires', () => {
  assert.equal(lookColourShown('Black', PIECES, PIECE_COLOURS, true), '')
  assert.deepEqual(lookColourPatch('Black', PIECES, PIECE_COLOURS, true).pieces.map((p: { color: string }) => p.color),
    ['Black', 'Black', 'Black'], 'picking the colour it used to show reaches every piece')
  const uncoloured = [{ garment: 'wool sweater', color: '' }, { garment: 'skirt', color: 'Black' }]
  assert.equal(lookColourShown('Black', uncoloured, PIECE_COLOURS, true), '', 'a piece with no colour is a mix too')
})

test('a look whose pieces all wear the look colour shows it', () => {
  const allBlack = PIECES.map(piece => ({ ...piece, color: 'Black' }))
  assert.equal(lookColourShown('Black', allBlack, PIECE_COLOURS, true), 'Black')
})

test('with no pieces, or on a setting that does not declare it, the stored colour shows', () => {
  assert.equal(lookColourShown('Black', [], PIECE_COLOURS, true), 'Black')
  assert.equal(lookColourShown('Black', PIECES, PIECE_COLOURS, false), 'Black')
  assert.equal(lookColourShown('', [], PIECE_COLOURS, true), '')
})

test('a scheme or an empty look colour shows as stored over mixed pieces', () => {
  assert.equal(lookColourShown('Metallic', PIECES, PIECE_COLOURS, true), 'Metallic')
  assert.equal(lookColourShown('Multicolour', PIECES, PIECE_COLOURS, true), 'Multicolour')
  assert.equal(lookColourShown('', PIECES, PIECE_COLOURS, true), '')
})

test('the label says ALL PIECES only while the stored colour is empty or a piece colour', () => {
  assert.equal(lookColourSetsPieces('Black', PIECES, PIECE_COLOURS, true), true)
  assert.equal(lookColourSetsPieces('', PIECES, PIECE_COLOURS, true), true)
  assert.equal(lookColourSetsPieces('Metallic', PIECES, PIECE_COLOURS, true), false)
  assert.equal(lookColourSetsPieces('Black', [], PIECE_COLOURS, true), false, 'no pieces, no label')
  assert.equal(lookColourSetsPieces('Black', PIECES, PIECE_COLOURS, false), false,
    'a setting that does not declare it keeps the plain label')
})
