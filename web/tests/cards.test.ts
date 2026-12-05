                                                                         
  
                                          
  
                                                                              
                                                                             
                                                                            
                                                                            
                                                                   
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

import { cardsFor, markFor } from '../src/onboard/cards.ts'
import type { Ladder, Stage } from '../src/onboard/wire.ts'

function stage(id: string, over: Partial<Stage> = {}): Stage {
  return {
    id, n: 1, label: id, question: `${id}?`, state: 'current',
    headline: '', checks: [], fields: [], actions: [], modes: [], mode: '',
    blocked_by: '', resettable: false, ...over,
  }
}

function ladder(renderer: Stage, ...more: Stage[]): Ladder {
  return {
    stages: [stage('machine'), renderer, stage('stocked'), stage('first'), ...more],
    current: 'renderer', complete: false, config_read_only: false,
    config_host: '', version: 'test', simulating: false,
  }
}

const RENDERER = (mode: string) => stage('renderer', {
  mode,
  modes: [
    { id: 'local', label: 'I already run ComfyUI', detail: '' },
    { id: 'rented', label: 'Rent a GPU by the hour', detail: '' },
  ],
  fields: [
    { name: 'COMFY_URL', label: 'Renderer address', control: 'text',
      secret: false, value: '', state: 'not set', placeholder: '', options: [],
      optional: false, shadowed: [] },
    { name: 'RUNPOD_API_KEY', label: 'RunPod API key', control: 'password',
      secret: true, value: '', state: 'not set', placeholder: '', options: [],
      optional: false, shadowed: [] },
    { name: 'CIVITAI_TOKEN', label: 'Civitai token', control: 'password',
      secret: true, value: '', state: 'not set', placeholder: '', options: [],
      optional: false, shadowed: [] },
  ],
  checks: [
    { id: 'renderer.credit', label: 'Credit', severity: 'ok', value: '$20', fix: '', detail: '' },
    { id: 'renderer.rights', label: 'Key permissions', severity: 'ok', value: 'yes', fix: '', detail: '' },
    { id: 'renderer.downloads', label: 'Model downloads', severity: 'ok', value: 'set', fix: '', detail: '' },
    { id: 'renderer.drive', label: 'The disk', severity: 'warn', value: 'not yet', fix: '', detail: '' },
  ],
  actions: [
    { id: 'recheck', label: 'Check', kind: 'reload', danger: false, enabled: true, disabled_reason: '' },
    { id: 'probe_renderer', label: 'Test the connection', kind: 'probe', danger: false, enabled: true, disabled_reason: '' },
    { id: 'stock_drive', label: 'Set up the disk', kind: 'task', danger: true, enabled: true, disabled_reason: '' },
    { id: 'rent_pod', label: 'Rent a GPU', kind: 'task', danger: true, enabled: true, disabled_reason: '' },
  ],
})

test('every card asks at most one thing', () => {
                                                                          
                                                                             
                              
  for (const mode of ['local', 'rented', '']) {
    for (const card of cardsFor(ladder(RENDERER(mode)))) {
      const asks = card.fields.filter((one) => !one.optional)
      assert.ok(asks.length <= 1,
        `${card.id} asks ${asks.length} things: ${asks.map((f) => f.label).join(', ')}`)
    }
  }
})

test('every card offers at most one control of its own', () => {
  for (const mode of ['local', 'rented']) {
    for (const card of cardsFor(ladder(RENDERER(mode)))) {
      assert.ok(card.action === undefined || typeof card.action.id === 'string')
    }
  }
})

test('the rented branch is token, key, then one setup card -- and no login', () => {
                                                                             
                                                                             
                                                                      
                                                                           
                                                                             
  const ids = cardsFor(ladder(RENDERER('rented'))).map((one) => one.id)
  assert.deepEqual(ids, [
    'machine',
    'renderer.choose',
    'renderer.civitai',
    'renderer.runpod',
    'renderer.setup',
    'stocked',
    'first',
  ])
})

const WRITER_STAGE: Stage = {
  id: 'writer', n: 4, label: 'The writer', question: 'Can it write a prompt?', state: 'degraded',
  headline: '', checks: [], modes: [], mode: '', blocked_by: '', resettable: true,
  fields: [{ name: 'WRITER_API_KEY', label: 'OpenRouter API key', control: 'password', secret: true, value: '',
             state: 'not set', placeholder: '', options: [], optional: false, shadowed: [] }],
  actions: [{ id: 'probe_writer', label: 'Test the writer', kind: 'probe', danger: false, enabled: true, disabled_reason: '' }],
}

test('every key is asked for before the plan: Civitai, OpenRouter, RunPod', () => {
  const cards = cardsFor(ladder(RENDERER('rented'), WRITER_STAGE))
  assert.deepEqual(cards.map((one) => one.id), [
    'machine',
    'renderer.choose',
    'renderer.civitai',
    'writer.key',
    'renderer.runpod',
    'renderer.setup',
    'stocked',
    'first',
  ])
  assert.deepEqual(cards.map((_one, i) => markFor(cards, i).step), [1, 2, 2, 2, 2, 2, 3, 4],
    'the writer key is part of the same step as the other keys')
})

test('the writer card calls itself ready only after the test has passed', () => {
  const find = (tested: boolean) => cardsFor({ ...ladder(RENDERER('rented'), WRITER_STAGE), writer_tested: tested })
    .find((one) => one.id === 'writer.key')
  assert.equal(find(false)?.question, 'What is your OpenRouter key?')
  assert.equal(find(true)?.question, 'The writer is ready.')
})

test('the progress mark counts stages, not cards', () => {
                                                                           
                                                                              
                                                                              
  const cards = cardsFor(ladder(RENDERER('rented')))
  assert.equal(markFor(cards, 0).of, 4)
  const marks = cards.map((_one, i) => markFor(cards, i).step)
  assert.deepEqual(marks, [1, 2, 2, 2, 2, 3, 4])
})

test('moving between cards fetches nothing', () => {
                                                                             
                                                                              
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  const next = /onNext=\{[^}]*\}\}/.exec(source)
  assert.ok(next !== null, 'the onNext handler moved; this test must follow it')
  assert.ok(!next[0].includes('reload'),
    'moving must not re-ask the server where the operator is')
})

test('the version in the corner can be selected and copied', () => {
                                                                             
                                                                          
  const source = readFileSync(
    new URL('../src/onboard/Frame.tsx', import.meta.url), 'utf8')
  assert.ok(!/pointerEvents: 'none'[\s\S]{0,120}\{version\}/.test(source),
    'the version exists to be pasted into a bug report')
})

test('every call the walk makes keeps its identity', () => {
                                                                           
                                                                           
                                                                              
                                                                               
                                                                           
  const source = readFileSync(
    new URL('../src/onboard/wire.ts', import.meta.url), 'utf8')
  for (const name of ['job', 'pod', 'preflight', 'stopPod', 'leasePod', 'save', 'choose', 'run']) {
    assert.ok(new RegExp(`const ${name} = useCallback\\(`).test(source),
      `${name} is handed to effects and callbacks; it must be memoised`)
  }
                                                                        
                                                                               
                                                                          
  const hook = source.slice(source.indexOf('export function useSetup'))
  const returned = /return \{[\s\S]*?\n  \}/.exec(hook)
  assert.ok(returned !== null)
  assert.ok(!returned[0].includes('=>'),
    'a closure built inside the returned object is a new function every render')
})

test('a card holds the walk until its own check has passed', () => {
                                                                            
                                                                             
                                                                    
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(/const held = /.test(source), 'the hold moved; this test must follow it')
  assert.ok(/run: onNext, off: held \}/.test(source),
    'CONTINUE (or DONE, on the last writer card) must be off while a card is '
    + 'answering or has been refused')
})

test('a card shows the answer it was given, whole', () => {
                                                                            
                                                                          
                                                                              
                                                                              
                                 
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(/const rows = ahead !== null \? ahead\.rows : card\.checks/.test(source),
    'a check endpoint returns exactly one card\'s rows; show them')
})

test('arriving at a card drops the previous card\'s answer first', () => {
                                                                              
                                                                           
                                                                         
                                                                        
                                           
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  const before = source.indexOf('setAhead(null)')
  const decides = source.indexOf('const what = CHECK_FOR[cardNow]')
  assert.ok(before !== -1 && decides !== -1,
    'the arrival effect moved; this test must follow it')
  assert.ok(before !== -1 && before < decides,
    'the previous answer must go before this card decides what to ask')
})

test('a set-up disk shows a settled card and never a start on setup', () => {
  const resting = stage('renderer', {
    ...RENDERER('rented'), state: 'done',
    headline: 'Off, ready to start. The machine starts by itself when the Studio needs it.',
    actions: [{ id: 'recheck', label: 'Check', kind: 'reload', danger: false, enabled: true, disabled_reason: '' }],
  })
  const card = cardsFor(ladder(resting)).find((one) => one.id === 'renderer.setup')
  assert.ok(card !== undefined)
  assert.equal(card.question, 'Your disk is ready.')
  assert.equal(card.headline, resting.headline)
  assert.equal(card.action, undefined)
  const first = stage('renderer', {
    ...RENDERER('rented'),
    actions: [{ id: 'set_up_renderer', label: 'Set up the renderer', kind: 'task', danger: true, enabled: true, disabled_reason: '' }],
  })
  const setUp = cardsFor(ladder(first)).find((one) => one.id === 'renderer.setup')
  assert.equal(setUp?.question, 'Set up the renderer.')
  assert.equal(setUp?.action?.id, 'set_up_renderer')
})
