import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'

import { areaBetween, bigEnough, cropIn } from '../src/capture.ts'

const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castmaker-bug-report-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))

const entry = `
  import React from 'react';
  import {renderToStaticMarkup} from 'react-dom/server';
  import {BugButton, BugPanel} from './src/BugReport.tsx';
  export function button() {
    return renderToStaticMarkup(React.createElement(BugButton, { right: 'calc(340px + 22px)' }));
  }
  export function panel() {
    return renderToStaticMarkup(React.createElement(BugPanel, { onClose: () => {} }));
  }
`
await build({
  stdin: { contents: entry, resolveDir: webRoot, loader: 'tsx' },
  bundle: true, platform: 'node', format: 'cjs', outfile: join(bundleRoot, 'bug.cjs'),
  logLevel: 'silent', jsx: 'automatic',
})
const require = createRequire(import.meta.url)
const bug = require(join(bundleRoot, 'bug.cjs')) as { button: () => string, panel: () => string }

const KEYS = ['button', 'title', 'lead', 'capture', 'capture_again', 'drag', 'capture_refused', 'capture_failed',
  'comment', 'make', 'building', 'copied', 'copy_failed', 'failed', 'github', 'folder', 'folder_at', 'close'].map((one) => `bug.${one}`)
const LANGUAGES = ['en', 'fr', 'de', 'es', 'pt', 'ru', 'ja', 'zh-Hans', 'hi', 'ar']

function table(language: string): Record<string, string> {
  return JSON.parse(readFileSync(new URL(`../../packages/locales/${language}.json`, import.meta.url), 'utf8')) as Record<string, string>
}

test('a dragged rectangle is the same whichever corner it starts from', () => {
  assert.deepEqual(areaBetween(40, 30, 10, 5), { x: 10, y: 5, w: 30, h: 25 })
  assert.deepEqual(areaBetween(10, 5, 40, 30), { x: 10, y: 5, w: 30, h: 25 })
  assert.equal(bigEnough({ x: 0, y: 0, w: 8, h: 8 }), true)
  assert.equal(bigEnough({ x: 0, y: 0, w: 7, h: 200 }), false, 'a click without a drag takes no picture')
})

test('the crop follows the shared picture when it is sharper than the window', () => {
  const view = { w: 1000, h: 500 }
  assert.deepEqual(cropIn({ x: 100, y: 50, w: 200, h: 100 }, view, { w: 2000, h: 1000 }), { x: 200, y: 100, w: 400, h: 200 })
  assert.deepEqual(cropIn({ x: 100, y: 50, w: 200, h: 100 }, view, view), { x: 100, y: 50, w: 200, h: 100 })
})

test('the crop never leaves the shared picture', () => {
  const frame = { w: 1000, h: 500 }
  const crop = cropIn({ x: 900, y: 450, w: 400, h: 400 }, frame, frame)
  assert.deepEqual(crop, { x: 900, y: 450, w: 100, h: 50 })
  const outside = cropIn({ x: 5000, y: 5000, w: 10, h: 10 }, frame, frame)
  assert.ok(outside.x + outside.w <= frame.w && outside.y + outside.h <= frame.h && outside.w >= 1 && outside.h >= 1)
})

test('the bug button is one small mark with a name, and the panel stays closed until it is clicked', () => {
  const html = bug.button()
  assert.match(html, /class="machine-bug"/)
  assert.match(html, /aria-label="Report a bug"/)
  assert.match(html, /aria-expanded="false"/)
  assert.match(html, /<svg/)
  assert.doesNotMatch(html, /REPORT A BUG|role="dialog"/)
})

test('the panel asks for the screen, a capture and a comment, and nothing is sent before MAKE THE REPORT', () => {
  const html = bug.panel()
  assert.match(html, /role="dialog"/)
  for (const words of ['REPORT A BUG', 'Go to the screen where it went wrong, then capture it.', 'CAPTURE AN AREA', 'What went wrong?', 'MAKE THE REPORT']) {
    assert.ok(html.includes(words), words)
  }
  assert.doesNotMatch(html, /OPEN ON GITHUB|OPEN THE SCREENSHOT FOLDER|clipboard/, 'the links come after the report is made')
})

test('every language carries the bug words, and the folder line keeps its place for the path', () => {
  for (const language of LANGUAGES) {
    const words = table(language)
    for (const key of KEYS) assert.ok((words[key] ?? '').trim() !== '', `${language} ${key}`)
    assert.ok(words['bug.folder_at']!.includes('{path}'), `${language} bug.folder_at`)
  }
  const web = JSON.parse(readFileSync(new URL('../src/catalog/locales.en.json', import.meta.url), 'utf8')) as Record<string, string>
  for (const key of KEYS) assert.equal(web[key], table('en')[key], key)
})

test('the bug button sits beside the machine pill and the incoming frames move over for it', () => {
  const main = readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8')
  const pill = readFileSync(new URL('../src/MachinePill.tsx', import.meta.url), 'utf8')
  assert.match(main, /<BugButton right=\{`calc\(\$\{WIDE\} \+ 22px\)`\} \/>/)
  assert.match(main, /\.machine-bug \{ bottom: 44px !important; \}/)
  assert.match(pill, /right: `calc\(\$\{WIDE\} \+ \$\{22 \+ BUG_GAP\}px\)`/)
})
