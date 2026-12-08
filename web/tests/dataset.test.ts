import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

const ROOT = fileURLToPath(new URL('..', import.meta.url))
const read = (path: string) => readFileSync(join(ROOT, path), 'utf8')
const dataset = read('src/catalog/components/Dataset.tsx')
const css = read('src/catalog/components/Dataset.css')
const app = read('src/catalog/App.tsx')
const drawer = read('src/catalog/components/OutfitDrawer.tsx')
const LANGS = ['ar', 'de', 'en', 'es', 'fr', 'hi', 'ja', 'pt', 'ru', 'zh-Hans']

test('a filter keeps every other frame after the matches, faded', () => {
  assert.match(dataset, /return picked >= 0 \? \[picked, \.\.\.pf, \.\.\.cl, \.\.\.rest\] : \[\.\.\.pf, \.\.\.cl, \.\.\.rest\]/)
  assert.match(css, /\.dset \.tile\.k2\{opacity:\.16\}/)
})

test('resting on a frame shows it larger, one click opens it full screen, and nothing waits for a double click', () => {
  assert.match(dataset, /className="peek"/)
  assert.match(css, /\.dset \.peek\{position:fixed;[^}]*pointer-events:none/)
  assert.match(dataset, /onOpen\(pos\.get\(i\)/)
  assert.doesNotMatch(dataset, /onDoubleClick/)
  assert.match(dataset, /onClick=\{\(\) => \{ pickFrom\(view\[det\]!\); setDet\(-1\); \}\}>\{t\('dataset\.like_this'\)\}/,
    'the full-screen view takes the frame\'s tags with More like this')
})

test('DATASET is a tab only for a theme that declares the page', () => {
  assert.match(app, /PAGES\.filter\(\(\{ key \}\) => key !== 'dataset' \|\| !!vocab\.dataset\)/)
  assert.match(app, /\{page === 'dataset' && vocab\.dataset && <Dataset \/>\}/)
})

test('the new-set dialog carries a LOCATION dial that starts on a new location', () => {
  assert.match(drawer, /<RoomPicker room=\{room\} elsewhere=\{elsewhere\} busy=\{false\} own=\{false\} keepLabel=\{t\('set\.location_new'\)\}/)
  assert.match(drawer, /const \[room, setRoom\] = useState<Room>\(NEW_ROOM\)/)
  assert.match(drawer, /if \(extra\?\.room\) \{\s*await api\.post\(`\/api\/scenes\/\$\{created\.id\}\/locations`, extra\.room\)/,
    'the chosen room is the set\'s location before its write')
  assert.equal((drawer.match(/roomExtra\(freeExtra\(\)\)/g) || []).length, 2, 'QUEUE SET and ADVANCED both carry the room')
})

test('the new words exist in all ten languages', () => {
  for (const lang of LANGS) {
    const table = JSON.parse(read(`../packages/locales/${lang}.json`)) as Record<string, string>
    for (const key of ['nav.dataset', 'dataset.like_this', 'set.location_new', 'settings.defaults_dataset']) {
      assert.ok(table[key]?.trim(), `${lang} lacks ${key}`)
    }
  }
})
