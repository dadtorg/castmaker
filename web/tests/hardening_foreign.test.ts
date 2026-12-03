                                                                         
                           
  
                                                      
  
                                                                           
                                                                          
                                                                           
                                                                           
                                                                           
                                                      
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

import { Refused, foreignDetailOf } from '../src/onboard/wire.ts'

test('a plain refusal is not read as a foreign conflict', () => {
  assert.equal(foreignDetailOf(new Refused('That did not work.')), null)
})

test('a refusal with no detail at all is not read as a foreign conflict', () => {
  assert.equal(foreignDetailOf(new Refused('Nope', undefined)), null)
})

test('something that is not even a Refused is never a conflict', () => {
  assert.equal(foreignDetailOf(new Error('boom')), null)
  assert.equal(foreignDetailOf('a string'), null)
  assert.equal(foreignDetailOf(null), null)
})

test('the real shape: kind, foreign rows, and the ids to acknowledge', () => {
  const error = new Refused('These Castmaker disks already exist on your account.', {
    kind: 'stock_drive',
    foreign: [
      { kind: 'volume', id: 'vol_1', name: 'castden-abc123', monthly_usd: 3.5 },
      { kind: 'volume', id: 'vol_2', name: 'castden-def456', monthly_usd: 7 },
    ],
    acknowledge: ['vol_1', 'vol_2'],
  })
  const detail = foreignDetailOf(error)
  assert.ok(detail !== null)
  assert.equal(detail.kind, 'stock_drive')
  assert.deepEqual(detail.acknowledge, ['vol_1', 'vol_2'])
  assert.equal(detail.foreign.length, 2)
  assert.equal(detail.foreign[0]?.name, 'castden-abc123')
  assert.equal(detail.foreign[0]?.monthly_usd, 3.5)
})

test('a malformed row makes the whole read refuse rather than half-parse', () => {
  const missingId = new Refused('x', { foreign: [{ name: 'castden-abc' }], acknowledge: [] })
  assert.equal(foreignDetailOf(missingId), null)
  const notAnArray = new Refused('x', { foreign: 'nope', acknowledge: [] })
  assert.equal(foreignDetailOf(notAnArray), null)
  const badAcknowledge = new Refused('x', { foreign: [], acknowledge: [1, 2] })
  assert.equal(foreignDetailOf(badAcknowledge), null)
})

test('a missing kind or monthly_usd defaults rather than throwing', () => {
  const error = new Refused('x', { foreign: [{ id: 'vol_1', name: 'castden-abc' }], acknowledge: ['vol_1'] })
  const detail = foreignDetailOf(error)
  assert.ok(detail !== null)
  assert.equal(detail.foreign[0]?.kind, '')
  assert.equal(detail.foreign[0]?.monthly_usd, 0)
})

                                                                              
                                                                            
                                                                               

function onboardSource(): string {
  return readFileSync(new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
}

test('a task refused as a foreign conflict is never shown as an ordinary error', () => {
  const source = onboardSource()
  const perform = /const perform = useCallback\(async \(action: Action, extra\?[\s\S]*?\n  \}, \[run, reload\]\)/.exec(source)
  assert.ok(perform !== null, 'perform() moved; this test must follow it')
  assert.ok(perform[0].includes('foreignDetailOf(error)'),
    'perform must recognise the foreign-resource shape before rethrowing anything')
  assert.ok(perform[0].includes("action.kind === 'task'"),
    'only a task can spend money on a second disk; a probe or a save cannot hit this')
  assert.ok(perform[0].includes('setForeignPrompt('),
    'a recognised conflict becomes a panel, not a thrown Refused')
})

test('the retry resends the SAME task with acknowledge_foreign, not a fresh one', () => {
  const source = onboardSource()
  assert.ok(source.includes('perform(prompt.action, { acknowledge_foreign: prompt.acknowledge })'),
    'confirming must carry the exact ids the server named back to the same action')
})

test('cancelling clears the panel and sends nothing', () => {
  const source = onboardSource()
  assert.ok(source.includes('onCancel: () => setForeignPrompt(null),'),
    'Cancel must be a pure local dismissal')
})

test('the panel is scoped to the card that raised it', () => {
  const source = onboardSource()
  assert.ok(source.includes("foreignConfirm={foreignPrompt === null || foreignPrompt.action.id !== card.action?.id ? null"),
    'a confirmation from one card must not bleed onto another')
})

test('leaving the card clears a confirmation nobody answered', () => {
  const source = onboardSource()
  assert.ok(source.includes('setForeignPrompt(null)'))
  const before = source.indexOf('setAhead(null)')
  const clears = source.indexOf('setForeignPrompt(null)')
  const decides = source.indexOf('const what = CHECK_FOR[cardNow]')
  assert.ok(before !== -1 && clears !== -1 && decides !== -1)
  assert.ok(before < clears && clears < decides,
    'the panel is cleared in the same arrival effect that clears the live rows, before the next card asks anything')
})

test('the existing confirm-word behaviour for spending tasks is untouched', () => {
  const source = onboardSource()
  assert.ok(source.includes('run(action, action.danger ? action.id : undefined, extra)'),
    'a dangerous task must still carry its own id as the confirm word')
})
