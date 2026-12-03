import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

const webRoot = fileURLToPath(new URL('..', import.meta.url))
const result = await build({
  stdin: { contents: "export { paletteOptions, surprisePalette } from './src/catalog/components/LookPicker.tsx'", resolveDir: webRoot, loader: 'ts' },
  bundle: true, write: false, platform: 'node', format: 'cjs', logLevel: 'silent', jsx: 'automatic',
  external: ['react', 'react-dom'], loader: { '.css': 'empty', '.svg': 'empty', '.png': 'empty' },
})
const module: { exports: Record<string, any> } = { exports: {} }
new Function('module', 'exports', 'require', result.outputFiles[0]!.text)(module, module.exports, createRequire(import.meta.url))
const { paletteOptions, surprisePalette } = module.exports

const key = (pal: any[]) => pal.map((p: any) => `${p.color}|${p.pattern}|${p.fabric}`).join('/')

function viewOf(genre: string): any {
  const pack = JSON.parse(readFileSync(new URL(`../../packages/${genre}/genre.json`, import.meta.url), 'utf8'))
  const looks = pack.form.casting.looks
  const axes: any = Object.fromEntries((pack.form.outfit_axes ?? []).map((a: any) => [a.key, a]))
  const palettes: any[] = []
  for (const slot of looks.slots ?? []) {
    for (const pal of [...(slot.palettes ?? []), ...(slot.themes ?? []).flatMap((t: any) => t.palettes ?? [])]) palettes.push(pal)
  }
  const entries = looks.library.entries.map((e: any) => ({
    id: e.id, kind: e.kind, rating: e.rating ?? '', name: e.name ?? '', used: 0, preview: null,
    pattern: e.pattern ?? 'Solid', pieces: e.pieces ?? [],
  }))
  return {
    kinds: looks.library.kinds, kind_used: {}, her_kinds: {}, her_colors: [], entries,
    patterns: axes.pattern?.options ?? [], fabrics: [], swatches: pack.form.color_swatches, palettes,
    picker: looks.library.picker,
  }
}

for (const genre of ['rpg']) {
  test(`${genre}: every surprise is a palette the step lists`, () => {
    const v = viewOf(genre)
    for (const entry of v.entries) {
      for (const ord of ['popular', 'uncommon']) {
        for (let roll = 0; roll < 12; roll++) {
          const { palette, patterned } = surprisePalette(v, entry, ord, false)
          const listed = [
            ...paletteOptions(v, entry, ord, patterned),
            ...paletteOptions(v, entry, ord === 'popular' ? 'uncommon' : 'popular', false),
          ].map(key)
          assert.ok(listed.includes(key(palette)), `${entry.id} ${ord}: ${key(palette)}`)
        }
      }
    }
  })
}

test('rpg: a caster robe under Popular wears only the colours its story offers', () => {
  const v = viewOf('rpg')
  const robes = v.entries.filter((e: any) => e.kind === 'caster robes')
  assert.ok(robes.length > 0)
  const story = new Set(v.picker.curated['caster robes'].solids)
  for (const entry of robes) {
    for (let roll = 0; roll < 40; roll++) {
      const { palette } = surprisePalette(v, entry, 'popular', false)
      const main = palette[0].color
      assert.ok(story.has(main), `${entry.id}: ${main}`)
    }
  }
})
