                                                                                   
  
                                                     
  
                                                                              
                                                                              
                                                                             
                                                                              
                                                                        
   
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

function field(name: string, over: Partial<Stage['fields'][number]> = {}) {
  return {
    name, label: name, control: 'text', secret: false, value: '',
    state: 'not set', placeholder: '', options: [], optional: false,
    shadowed: [], ...over,
  }
}

const WRITER = stage('writer', {
  question: 'How should Castmaker write prompts?',
  fields: [
    field('WRITER_URL'),
    field('WRITER_MODEL'),
    field('WRITER_API_KEY', { secret: true }),
  ],
  actions: [
    { id: 'probe_writer', label: 'Test the writer', kind: 'probe', danger: false, enabled: true, disabled_reason: '' },
  ],
})

function ladderWith(...extra: Stage[]): Ladder {
  return {
    stages: [stage('machine'), stage('renderer', { modes: [] }), stage('stocked'), stage('first'), ...extra],
    current: 'first', complete: false, config_read_only: false,
    config_host: '', version: 'test', simulating: false,
  }
}

test('cardsFor appends the writer sequence after the walk, off it', () => {
  const cards = cardsFor(ladderWith(WRITER))
  const ids = cards.map((one) => one.id)
  assert.deepEqual(ids.slice(-1), ['writer.key'],
    'one writer card, the OpenRouter key, comes last')
  assert.ok(ids.slice(0, -1).every((id) => !id.startsWith('writer.')),
    'nothing before it belongs to the writer')
})

test('every writer card still asks at most one thing', () => {
  for (const card of cardsFor(ladderWith(WRITER))) {
    if (card.stage !== 'writer') continue
    const asks = card.fields.filter((one) => !one.optional)
    assert.ok(asks.length <= 1, `${card.id} asks ${asks.length} things`)
  }
})

test('the one writer card carries the probe_writer action', () => {
  const cards = cardsFor(ladderWith(WRITER)).filter((one) => one.stage === 'writer')
  assert.equal(cards.length, 1, 'the writer asks for its key and nothing else')
  assert.equal(cards[0]?.action?.id, 'probe_writer')
})

test('a ladder with no writer stage gets no writer cards at all', () => {
  const cards = cardsFor(ladderWith())
  assert.ok(!cards.some((one) => one.stage === 'writer'))
})

test('markFor never counts the writer sequence as an extra part of the walk', () => {
  const withWriter = cardsFor(ladderWith(WRITER))
  const withoutWriter = cardsFor(ladderWith())
                                                                              
                                                                         
                                                            
  assert.equal(markFor(withoutWriter, 0).of, 4)
  assert.equal(markFor(withWriter, 0).of, 4)
})

test('a writer card reports itself as fully walked, not a fifth part', () => {
  const cards = cardsFor(ladderWith(WRITER))
  const at = cards.findIndex((one) => one.stage === 'writer')
  const mark = markFor(cards, at)
  assert.equal(mark.of, 4)
  assert.equal(mark.step, 4, 'the writer sits past the last real part of the walk')
})

test('markFor is asked for an index past the end without throwing', () => {
  const cards = cardsFor(ladderWith(WRITER))
  assert.doesNotThrow(() => markFor(cards, cards.length + 5))
})

                                                                              
                                                                         
                                                                            
                                                                      
                                                                               

function onboardSource(): string {
  return readFileSync(new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
}

test('the crash is gone: nothing sets the walk to -1 any more', () => {
  const source = onboardSource()
  assert.ok(!/setAt\(-1\)/.test(source),
    'cards[-1] is undefined, and every read after it assumed a card exists')
})

test('every card read is clamped on both ends', () => {
  const source = onboardSource()
  const clamps = source.match(/Math\.max\(0, Math\.min\(at, cards(?:For\(ladder\))?\.length - 1\)\)/g) ?? []
  assert.ok(clamps.length >= 2,
    `found ${clamps.length} clamped reads; both the live render and the `
    + 'card-change effect must guard the low end as well as the high one')
})

test('Finished is reached by what the card is, not by its position in the list', () => {
                                                                                
                                                                      
                                                                         
                                       
  const source = onboardSource()
  assert.ok(!/at >= cards\.length - 1 && card\.stage === 'first'/.test(source),
    'Finished must not depend on being the last card in the list')
  assert.ok(/card\.stage === 'first' && done/.test(source),
    'Finished is the settled first-stage card, wherever it sits')
})

test('Finished jumps to the writer sequence\'s real first index, never -1', () => {
  const source = onboardSource()
  assert.ok(/writerStart = cards\.findIndex/.test(source),
    'the first writer card is found by its own stage, not hardcoded')
  assert.ok(/onWriter=\{\(\) => \{ if \(writerStart >= 0\) setAt\(writerStart\) \}\}/.test(source),
    'Finished\'s own button must guard an absent writer stage rather than jump blind')
})

test('the writer card reads DONE only once a renderer exists, and then returns to Finished', () => {
  const source = onboardSource()
  assert.ok(/isWriterCard && writerLast \? 'DONE' : 'CONTINUE'/.test(source),
    'before the rental the walk goes on to the RunPod key, so the button says CONTINUE')
  assert.ok(/card\.id === 'writer\.key' && writerLast && firstIndex >= 0 \? firstIndex/.test(source),
    'pressing DONE must land back on the settled first-stage card, not advance past the end')
})

test('the walk stays on the writer card until the test has passed', () => {
  const source = onboardSource()
  assert.ok(/isWriterCard \? !writerTested :/.test(source),
    'TEST THE WRITER stays the only way forward until the server has recorded a pass')
  assert.ok(/card\.stage === 'writer' \? ladder\.writer_tested === true : settled\(stage\)/.test(source),
    'listing the models proves nothing about the key, so only the test settles this card')
})

test('a failed writer test says why and shows the walk as untested', () => {
  const source = onboardSource()
  const failed = /action\.id === 'probe_writer' && answer\?\.\['ok'\] === false\) \{[\s\S]*?\n      \}/.exec(source)
  assert.ok(failed !== null, 'perform() stopped checking the test; this test must follow it')
  assert.ok(failed[0].includes('await reload()'), 'a key that used to pass must stop showing CONTINUE')
  assert.ok(failed[0].includes('new Refused('), 'the reason reaches the screen')
})

test('opening on #writer skips the welcome screen', () => {
  const source = onboardSource()
  assert.ok(/useState\(entry === 'writer' \|\| /.test(source),
    '`started` must already be true when entering straight on the writer hash')
})

test('the #writer entry jumps to the first writer card exactly once', () => {
  const source = onboardSource()
  assert.ok(/entry !== 'writer' \|\| enteredWriter \|\| ladder === null/.test(source),
    'the jump must wait for the ladder (cardsFor needs it) and never repeat')
})

function mainSource(): string {
  return readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8')
}

test('main.tsx reads the writer hash once and routes it to setup', () => {
  const source = mainSource()
  assert.ok(/window\.location\.hash === '#writer'/.test(source))
  assert.ok(/entry === 'writer'.*return <Onboard entry="writer"/.test(source.replace(/\n/g, ' ')),
    'the writer hash must open Onboard in its writer entry, not whatever Studio would pick')
})

test('the writer hash overrides the settled-install redirect to Studio', () => {
  const source = mainSource()
  const effect = /useEffect\(\(\) => \{\s*if \(entry === 'writer'\) return[\s\S]*?\}, \[\]\)/.exec(source)
  assert.ok(effect !== null, 'the second-day redirect effect moved; this test must follow it')
  assert.ok(effect[0].includes("api.get<Ladder>('/api/setup/ladder')"),
    'the redirect decides from the ladder, not from a guess')
})
