                                                                             
  
                                                       
  
                                                                              
                                                                           
                                                                               
                                                                             
                                                                           
                                                                       
                                                                          
  
                                                                          
                                                       
                                                                          
                                                                           
                                                    
   
import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'

const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castden-exposure-render-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))

const entry = `
  import React from 'react';
  import {renderToStaticMarkup} from 'react-dom/server';
  import {Step} from './src/onboard/Onboard.tsx';
  export function renderStep(props) {
    return renderToStaticMarkup(React.createElement(Step, props));
  }
`
await build({
  stdin: { contents: entry, resolveDir: webRoot, loader: 'tsx' },
  bundle: true, platform: 'node', format: 'cjs', outfile: join(bundleRoot, 'step.cjs'),
  logLevel: 'silent', jsx: 'automatic',
})
const require = createRequire(import.meta.url)
const mod = require(join(bundleRoot, 'step.cjs')) as {
  renderStep: (props: Record<string, unknown>) => string
}

const noop = () => undefined
const noSave = async () => true
const fetchReport = async () => ({ text: '' })

function stage(over: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    id: 'renderer', n: 2, label: 'The renderer',
    question: 'Where is your ComfyUI?', state: 'current',
    headline: '', checks: [], fields: [], actions: [], modes: [], mode: '',
    blocked_by: '', resettable: true, ...over,
  }
}

function field(name: string, over: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    name, label: name, control: 'text', secret: false, value: '',
    state: 'not set', placeholder: '', options: [], optional: false,
    shadowed: [], ...over,
  }
}

const EXPOSURE_CHECK = {
  id: 'renderer.exposure',
  label: 'Renderer exposure',
  severity: 'warn',
  value: 'This address answers from more than this computer, with no token set.',
  fix: '',
  detail: '',
}

                                                                        
                                                                     
                                                  
function addressCard(over: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    id: 'renderer.address',
    stage: 'renderer',
    eyebrow: 'The renderer',
    question: 'Where is your ComfyUI?',
    fields: [field('COMFY_URL', { value: 'http://0.0.0.0:8188', state: 'set' })],
    checks: [EXPOSURE_CHECK],
    headline: 'renderer reachable at http://0.0.0.0:8188',
    ...over,
  }
}

function render(card: Record<string, unknown>, over: Record<string, unknown> = {}): string {
  return mod.renderStep({
    stage: stage(),
    step: 2, of: 4, done: true, busy: '', moving: false,
    says: '', said: '', frame: '', readOnly: false, version: '',
    card,
    ahead: null, asking: false,
    fetchReport,
    onRecheck: noop, onNext: noop, onBack: noop, onChoose: noop,
    onSave: noSave, onRun: noop,
    foreignConfirm: null,
    ...over,
  })
}

                                                                              
                                
                                                                               

test('the exposure warning is drawn even though the card also has a non-empty headline', () => {
  const html = render(addressCard())
                                                                   
                                                                          
                                                      
  assert.match(html, /renderer reachable at http:\/\/0\.0\.0\.0:8188/,
    'the ordinary headline must still be shown')
  assert.match(html, /This address answers from more than this computer, with no token set\./,
    'the exposure warning must be shown too, not swallowed by the headline')
})

test('the warning survives even on a settled card (done: true), same as the review found', () => {
                                                                              
                                                                           
                                                                     
  const html = render(addressCard(), { done: true })
  assert.match(html, /This address answers from more than this computer/)
})

test('a card with the same one-check shape but no headline still shows it via the old fallback', () => {
                                                            
                                                                          
                                                                        
  const html = render(addressCard({ headline: '' }))
  assert.match(html, /This address answers from more than this computer/)
})

test('no exposure check means no exposure line, and nothing else regresses', () => {
  const html = render(addressCard({ checks: [] }))
  assert.doesNotMatch(html, /answers from more than this computer/)
  assert.match(html, /renderer reachable at http:\/\/0\.0\.0\.0:8188/)
})

test('a card that is not the address card is unaffected -- the read is by check id, not by card id', () => {
                                                                        
                                                                             
                                                                       
  const html = render({
    id: 'renderer.runpod', stage: 'renderer', eyebrow: 'The renderer',
    question: 'What is your RunPod key?', fields: [], checks: [], headline: '',
  })
  assert.doesNotMatch(html, /answers from more than this computer/)
})

test('the warning does not render while the card is busy, same as the rest of the status line', () => {
  const html = render(addressCard(), { busy: 'probe_renderer' })
  assert.doesNotMatch(html, /answers from more than this computer/)
})
