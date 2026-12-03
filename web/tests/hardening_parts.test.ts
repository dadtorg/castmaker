                                                                           
  
                                                    
  
                                                                              
                                                                            
                                                                             
                                                                       
          
  
                                                                         
                                                                           
                                                                        
           
   
import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'

const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castden-parts-render-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))

const entry = `
  import React from 'react';
  import {renderToStaticMarkup} from 'react-dom/server';
  import {shadowedNote, ForeignConfirm, RehearsalBanner} from './src/onboard/parts.tsx';
  const noop = () => {};
  export {shadowedNote};
  export function renderForeignConfirm(rows) {
    return renderToStaticMarkup(React.createElement(ForeignConfirm, {rows, onConfirm: noop, onCancel: noop, busy: false}));
  }
  export function renderRehearsalBanner() {
    return renderToStaticMarkup(React.createElement(RehearsalBanner, {}));
  }
`
await build({
  stdin: { contents: entry, resolveDir: webRoot, loader: 'tsx' },
  bundle: true, platform: 'node', format: 'cjs', outfile: join(bundleRoot, 'parts.cjs'),
  logLevel: 'silent', jsx: 'automatic',
})
const require = createRequire(import.meta.url)
const parts = require(join(bundleRoot, 'parts.cjs')) as {
  shadowedNote: (envName: string, shadowed: string[], secret: boolean) => string
  renderForeignConfirm: (rows: { kind: string, id: string, name: string, monthly_usd: number }[]) => string
  renderRehearsalBanner: () => string
}

                                                                              
                                             
                                                                               

test('nothing is said when nothing is shadowed', () => {
  assert.equal(parts.shadowedNote('RUNPOD_API_KEY', [], true), '')
})

test('the example sentence, verbatim', () => {
  assert.equal(
    parts.shadowedNote('RUNPOD_API_KEY', ['.env'], true),
    'A RUNPOD_API_KEY in your .env differs from the key saved here and is not used.',
  )
})

test('"environment" is named as the shell, not left as jargon', () => {
  assert.equal(
    parts.shadowedNote('RUNPOD_API_KEY', ['environment'], true),
    'A RUNPOD_API_KEY in your shell environment differs from the key saved here and is not used.',
  )
})

test('both layers are named together, joined with "and"', () => {
  const said = parts.shadowedNote('CIVITAI_TOKEN', ['environment', '.env'], true)
  assert.match(said, /your shell environment and \.env/)
  assert.match(said, /^A CIVITAI_TOKEN in /)
})

test('a non-secret field is shadowed as a value, not a key', () => {
  const said = parts.shadowedNote('COMFY_URL', ['.env'], false)
  assert.match(said, /differs from the value saved here/)
  assert.doesNotMatch(said, /the key saved here/)
})

                                                                              
                                                                             
                                                                               

test('the foreign-disk panel lists every row with its monthly cost', () => {
  const html = parts.renderForeignConfirm([
    { kind: 'volume', id: 'vol_9', name: 'castden-abc123', monthly_usd: 3.5 },
    { kind: 'volume', id: 'vol_10', name: 'castden-def456', monthly_usd: 7.0 },
  ])
  assert.match(html, /castden-abc123/)
  assert.match(html, /castden-def456/)
  assert.match(html, /\$3\.50/)
  assert.match(html, /\$7\.00/)
  assert.match(html, /Create a separate disk/)
  assert.match(html, /Cancel/)
})

test('the rehearsal banner says nothing is rented or downloaded', () => {
  const html = parts.renderRehearsalBanner()
  assert.match(html, /Rehearsal\. Nothing is rented and no model files are downloaded\./)
})

test('the rehearsal banner is sticky, not a bare fixed overlay', () => {
                                                                            
                                                                    
                                                                           
                                                                             
                                                                        
                                          
  const html = parts.renderRehearsalBanner()
  assert.match(html, /position:\s*sticky/, 'must not regress to `position: fixed`')
  assert.doesNotMatch(html, /position:\s*fixed/)
})
