import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const webRoot = fileURLToPath(new URL('..', import.meta.url))
const result = await build({
  stdin: { contents: "export { resolvePicks, RANDOM_PICK, WRITER_PICK } from './src/catalog/components/NewCardDialog.tsx'", resolveDir: webRoot, loader: 'ts' },
  bundle: true, write: false, platform: 'node', format: 'cjs', logLevel: 'silent', jsx: 'automatic',
  external: ['react', 'react-dom'], loader: { '.css': 'empty', '.svg': 'empty', '.png': 'empty' },
})
const loaded: { exports: Record<string, unknown> } = { exports: {} }
new Function('module', 'exports', 'require', result.outputFiles[0]!.text)(loaded, loaded.exports, createRequire(import.meta.url))
const { resolvePicks, RANDOM_PICK, WRITER_PICK } = loaded.exports as {
  resolvePicks: (picks: Record<string, string>, schema: Record<string, { label: string, enum?: string[] }>) => Record<string, string>
  RANDOM_PICK: string
  WRITER_PICK: string
}
const schema = { alignment: { label: 'Alignment', enum: ['Lawful good', 'Chaotic evil'] }, power: { label: 'Power', enum: ['Fire', 'None'] } }

test('an untouched dropdown leaves the attribute to the writer', () => {
  assert.deepEqual(resolvePicks({}, schema), {})
  assert.deepEqual(resolvePicks({ alignment: WRITER_PICK }, schema), {})
})

test('Random draws one real option at the press', () => {
  const picked = resolvePicks({ alignment: RANDOM_PICK }, schema)
  assert.ok(schema.alignment.enum.includes(picked.alignment!))
  assert.deepEqual(Object.keys(picked), ['alignment'])
})

test('a value the person picks holds', () => {
  assert.deepEqual(resolvePicks({ alignment: 'Chaotic evil', power: 'None' }, schema), { alignment: 'Chaotic evil', power: 'None' })
})
