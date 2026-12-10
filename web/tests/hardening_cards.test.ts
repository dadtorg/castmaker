                                                                             
                                                                   
  
                                                    
  
                                                                       
                                                                             
                                                               
                                                                            
                                     
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

import { cardsFor } from '../src/onboard/cards.ts'
import type { Field, Ladder, Stage } from '../src/onboard/wire.ts'

function stage(id: string, over: Partial<Stage> = {}): Stage {
  return {
    id, n: 1, label: id, question: `${id}?`, state: 'current',
    headline: '', checks: [], fields: [], actions: [], modes: [], mode: '',
    blocked_by: '', resettable: false, ...over,
  }
}

function field(name: string, over: Partial<Field> = {}): Field {
  return {
    name, label: name, control: 'text', secret: false, value: '',
    state: 'not set', placeholder: '', options: [], optional: false,
    shadowed: [], ...over,
  }
}

function ladderWith(renderer: Stage, stocked: Stage = stage('stocked')): Ladder {
  return {
    stages: [stage('machine'), renderer, stocked, stage('first')],
    current: 'renderer', complete: false, config_read_only: false,
    config_host: '', version: 'test', simulating: false,
  }
}

test('the RunPod key card KEEPs the release row, first', () => {
  const renderer = stage('renderer', {
    mode: 'rented',
    modes: [{ id: 'local', label: 'local', detail: '' }, { id: 'rented', label: 'rented', detail: '' }],
    fields: [field('RUNPOD_API_KEY', { secret: true })],
    checks: [
      { id: 'renderer.release', label: 'Release', severity: 'fail', value: 'Renting is off.', fix: '--qualify-candidate', detail: '' },
      { id: 'renderer.credit', label: 'Credit', severity: 'ok', value: '$20', fix: '', detail: '' },
      { id: 'renderer.rights', label: 'Rights', severity: 'ok', value: 'yes', fix: '', detail: '' },
      { id: 'renderer.checked', label: 'Checked', severity: 'ok', value: '', fix: '', detail: '' },
    ],
    actions: [{ id: 'recheck', label: 'Check', kind: 'reload', danger: false, enabled: true, disabled_reason: '' }],
  })
  const card = cardsFor(ladderWith(renderer)).find((one) => one.id === 'renderer.runpod')
  assert.ok(card !== undefined)
  assert.deepEqual(card.checks.map((one) => one.id),
    ['renderer.release', 'renderer.credit', 'renderer.rights', 'renderer.checked'],
    'renderer.release must be the first row, matching /setup/check/runpod\'s own order')
})

test('a fetched release row is never dropped by the KEEP list', () => {
                                                                     
                                                                              
                                                                          
                                                                           
                                                                     
  const renderer = stage('renderer', {
    mode: 'rented',
    modes: [{ id: 'rented', label: 'rented', detail: '' }],
    checks: [{ id: 'renderer.release', label: 'Release', severity: 'ok', value: 'qualified 2026.09.07.1', fix: '', detail: '' }],
  })
  const card = cardsFor(ladderWith(renderer)).find((one) => one.id === 'renderer.runpod')
  assert.ok(card?.checks.some((one) => one.id === 'renderer.release'))
})

test('the one renderer setup card KEEPS the disk, price and foreign-disk rows', () => {
  const renderer = stage('renderer', {
    mode: 'rented',
    modes: [{ id: 'rented', label: 'rented', detail: '' }],
    checks: [
      { id: 'renderer.drive', label: 'Disk', severity: 'ok', value: 'ready', fix: '', detail: '' },
      { id: 'renderer.price', label: 'Price', severity: 'ok', value: '$0.69/h', fix: '', detail: '' },
      { id: 'renderer.disk.foreign', label: 'Existing disks', severity: 'warn',
        value: 'castden-abc123 already exists.', fix: '', detail: '' },
    ],
    actions: [
      { id: 'stock_drive', label: 'Set up the disk', kind: 'task', danger: true, enabled: true, disabled_reason: '' },
      { id: 'rent_pod', label: 'Rent a GPU', kind: 'task', danger: true, enabled: true, disabled_reason: '' },
      { id: 'set_up_renderer', label: 'Set up the renderer', kind: 'task', danger: true, enabled: true, disabled_reason: '' },
    ],
  })
  const cards = cardsFor(ladderWith(renderer))
  const setup = cards.find((one) => one.id === 'renderer.setup')
  assert.deepEqual(setup?.checks.map((one) => one.id), ['renderer.drive', 'renderer.price', 'renderer.disk.foreign'])
  assert.equal(setup?.action?.id, 'set_up_renderer')
  assert.equal(setup?.question, 'Set up the renderer.')
  assert.equal(cards.find((one) => one.id === 'renderer.disk'), undefined)
  renderer.actions = renderer.actions.map((one) => one.id === 'set_up_renderer' ? { ...one, label: 'Start the machine' } : one)
  assert.equal(cardsFor(ladderWith(renderer)).find((one) => one.id === 'renderer.setup')?.question, 'Start the machine.')
})

test('the address card carries the LAN-exposure warning row', () => {
  const renderer = stage('renderer', {
    mode: 'local',
    modes: [{ id: 'local', label: 'local', detail: '' }],
    checks: [{ id: 'renderer.exposure', label: 'Exposure', severity: 'warn', value: 'Reachable from your whole network.', fix: '', detail: '' }],
  })
  const card = cardsFor(ladderWith(renderer)).find((one) => one.id === 'renderer.address')
  assert.ok(card !== undefined)
  assert.deepEqual(card.checks.map((one) => one.id), ['renderer.exposure'])
})

test('COMFY_MODELS_DIR is hidden when nothing needs it', () => {
  const stocked = stage('stocked', { fields: [field('COMFY_MODELS_DIR', { optional: true, needed: false })] })
  const card = cardsFor(ladderWith(stage('renderer', { modes: [] }), stocked))
    .find((one) => one.id === 'stocked')
  assert.deepEqual(card?.fields, [])
})

test('COMFY_MODELS_DIR shows up exactly when needed is true, and never blocks CONTINUE', () => {
  const stocked = stage('stocked', { fields: [field('COMFY_MODELS_DIR', { optional: true, needed: true })] })
  const card = cardsFor(ladderWith(stage('renderer', { modes: [] }), stocked))
    .find((one) => one.id === 'stocked')
  assert.equal(card?.fields.length, 1)
  assert.equal(card?.fields[0]?.name, 'COMFY_MODELS_DIR')
                                                                         
                                                                           
                                                                            
  assert.equal(card?.fields[0]?.optional, true)
})

test('every other optional field on stocked stays hidden as before', () => {
  const stocked = stage('stocked', {
    fields: [field('SOMETHING_ELSE', { optional: true }), field('REQUIRED_THING', { optional: false })],
  })
  const card = cardsFor(ladderWith(stage('renderer', { modes: [] }), stocked))
    .find((one) => one.id === 'stocked')
  assert.deepEqual(card?.fields.map((one) => one.name), ['REQUIRED_THING'])
})

                                                                              
                                                             
                                                                               

function onboardSource(): string {
  return readFileSync(new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
}

test('the rented option carries rent_blocked as a warning, never as unavailable', () => {
  const source = onboardSource()
  assert.ok(source.includes("warn: one.id === 'rented' ? (stage.rent_blocked ?? '') : (one.warn ?? '')"),
    'rent_blocked must be read onto the rented option specifically')
  assert.ok(!/unavailable: .*rent_blocked/.test(source),
    'the option must stay selectable so the refusal can be read in full')
})

test('Choice renders a warn line under the option it belongs to', () => {
  const parts = readFileSync(new URL('../src/onboard/parts.tsx', import.meta.url), 'utf8')
  assert.ok(parts.includes('option.warn !== undefined && option.warn !== \'\''))
})
