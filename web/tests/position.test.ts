                                                                            
  
                                                                             
                                                                           
  
                                                                  
                                                                              
                                                                              
                                         
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

import {
  billing, measuredAgo, needsWord, nextAction, nothingToPress, positionIn,
  shownStep, standingOf, stepsOf, tallyOf, verdictLine,
  type State, type StateChange, type StateFact,
} from '../src/onboard/position.ts'

                                             
  
                                                                             
                                                                                
                                                                             
                                                                                
   
function codeOf(relative: string): string {
  const raw = readFileSync(new URL(relative, import.meta.url), 'utf8')
  return raw
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .split('\n')
    .map((line) => line.replace(/\/\/.*$/, ''))
    .join('\n')
}

function fact(id: string, group: string,
              verdict: 'true' | 'false' | 'unknown'): StateFact {
  return { id, group, verdict, question: `is ${id}`, because: 'because', said: '', needs: [] }
}

function change(id: string, group: string, over: Partial<StateChange> = {}): StateChange {
  return {
    fact: id, action: `do_${id}`, question: `is ${id}`, todo: `Do ${id}.`,
    because: 'because',
    group, cost: 'free', auto: true, blocked: false, refusal: '', needs: {},
    starts_hourly: 0, starts_monthly: 0, moves_gb: 0, confirm: '', ...over,
  }
}

function state(over: Partial<State> = {}): State {
  return {
    facts: [], groups: ['COMPUTER', 'ACCOUNT', 'DISK', 'MACHINE'],
    plan: [], next: '', complete: false, unknown: [],
    totals: { starts_hourly: 0, starts_monthly: 0, moves_gb: 0 },
    running: null, elsewhere: [], asked_provider: true, version: 'test',
    ...over,
  }
}

test('the module exports no way to set a position', () => {
                                                                         
                                                                         
                                                
                                                                              
                                                                               
                                                                            
                                                                              
                                                   
  const source = codeOf('../src/onboard/position.ts')
  for (const forbidden of ['setPosition', 'setAt', 'advance', 'goNext', 'useState']) {
    const used = new RegExp(`\\b${forbidden}\\s*[(=]|function\\s+${forbidden}\\b`)
    assert.ok(!used.test(source),
      `position.ts holds ${forbidden}, which is the number this file exists `
      + 'to remove')
  }
})

test('position is the group holding the fact the server says is next', () => {
  const held = state({
    facts: [fact('C1', 'COMPUTER', 'true'), fact('D1', 'DISK', 'false')],
    next: 'D1',
  })
  assert.equal(positionIn(held), 2)
})

test('a fact becoming true moves the walk with no action taken', () => {
                                                                           
  const before = state({
    facts: [fact('C1', 'COMPUTER', 'false'), fact('D1', 'DISK', 'false')],
    next: 'C1',
  })
  assert.equal(positionIn(before), 0)

  const after = state({
    facts: [fact('C1', 'COMPUTER', 'true'), fact('D1', 'DISK', 'false')],
    next: 'D1',
  })
  assert.equal(positionIn(after), 2, 'the walk did not follow the world')
})

test('finishing a step does not return you to it', () => {
                                                                              
                                                               
  const held = state({
    facts: [
      fact('C1', 'COMPUTER', 'true'),
      fact('A1', 'ACCOUNT', 'true'),
      fact('D1', 'DISK', 'true'),
      fact('D4', 'DISK', 'true'),
      fact('M1', 'MACHINE', 'false'),
    ],
    next: 'M1',
  })
  const at = positionIn(held)
  assert.equal(stepsOf(held)[at]?.group, 'MACHINE',
    'a finished disk still showed the disk step')
  assert.equal(stepsOf(held)[2]?.done, true)
})

test('nothing next and everything true stands at the end', () => {
  const held = state({
    facts: [fact('C1', 'COMPUTER', 'true'), fact('M1', 'MACHINE', 'true')],
    next: '', complete: true,
  })
  assert.equal(positionIn(held), 3)
})

test('nothing next but something unfinished stands where the gap is', () => {
                                                                       
                                                                           
                    
  const held = state({
    facts: [fact('C1', 'COMPUTER', 'true'), fact('D1', 'DISK', 'unknown')],
    next: '',
  })
  assert.equal(stepsOf(held)[positionIn(held)]?.group, 'DISK')
})

test('unknown is not done, and it is not failing either', () => {
  const held = state({ facts: [fact('D1', 'DISK', 'unknown')] })
  const step = stepsOf(held).find((one) => one.group === 'DISK')
  assert.equal(step?.done, false, 'an unmeasured fact was counted as finished')
  assert.equal(step?.unknown, true, 'an unmeasured fact was not flagged as such')
})

test('looking back is clamped and never runs ahead of the walk', () => {
                                                                              
                                                  
  const held = state({
    facts: [fact('C1', 'COMPUTER', 'false'), fact('M1', 'MACHINE', 'false')],
    next: 'C1',
  })
  assert.equal(shownStep(held, null), 0)
  assert.equal(shownStep(held, 3), 0, 'looking ran ahead of the walk')
  assert.equal(shownStep(held, -5), 0)
})

test('a blocked change is shown and not offered', () => {
                                                                             
                 
  const held = state({
    plan: [
      change('M1', 'MACHINE', { blocked: true, refusal: 'D1 is not true' }),
      change('C6', 'COMPUTER'),
    ],
  })
  assert.equal(nextAction(held)?.fact, 'C6')
  assert.equal(held.plan.length, 2, 'a blocked change was dropped from view')
})

test('anything that spends needs the word typed', () => {
  const free = change('C6', 'COMPUTER', { confirm: '' })
  const spends = change('M1', 'MACHINE', { cost: 'spends', confirm: 'rent_pod' })
  assert.equal(needsWord(free), false)
  assert.equal(needsWord(spends), true)
})

test('a running machine is named on every screen', () => {
                                                                 
  const held = state({ running: { pod: 'castden-render-mac', hourly: 0.69, gpu: 'L4' } })
  assert.ok(billing(held).includes('castden-render-mac'))
  assert.ok(billing(held).includes('0.69'))
})

test('another computer machine is named and marked as not ours', () => {
  const held = state({ elsewhere: [{ name: 'castden-render-thinkpad', hourly: 1.29 }] })
  const said = billing(held)
  assert.ok(said.includes('thinkpad'))
  assert.ok(said.includes('another of your computers'))
})

test('an empty state does not throw', () => {
                                                                             
                                                          
  const held = state()
  assert.equal(typeof positionIn(held), 'number')
  assert.deepEqual(nextAction(held), null)
  assert.equal(billing(held), '')
})

                                                                              
                                                                     
  
                                                                            
  
                                                                              
                                                                             
                                                                           
                                     
                                                                               

test('a false fact with a button is the work, not a fault', () => {
  const held = state({
    facts: [fact('M1', 'MACHINE', 'false')],
    plan: [change('M1', 'MACHINE', { cost: 'spends', confirm: 'rent_pod' })],
  })
  assert.equal(standingOf(held.facts[0]!, held), 'todo',
    '"no machine of ours is running" was drawn as an error on the step whose '
    + 'entire purpose is to start one')
})

test('a false fact waiting on another fact is waiting, not a fault', () => {
  const held = state({
    facts: [fact('D4', 'DISK', 'false')],
    plan: [change('D4', 'DISK', { blocked: true, refusal: 'M1 is not true' })],
  })
  assert.equal(standingOf(held.facts[0]!, held), 'waiting')
})

test('unknown is never a fault', () => {
                                                                           
                                                                           
                                                   
  const held = state({ facts: [fact('C6', 'COMPUTER', 'unknown')] })
  assert.equal(standingOf(held.facts[0]!, held), 'waiting')
})

test('a false fact with nothing offered and nothing blocking IS a fault', () => {
                                                                           
                                                                             
                        
  const held = state({ facts: [fact('C1', 'COMPUTER', 'false')], plan: [] })
  assert.equal(standingOf(held.facts[0]!, held), 'wrong')
})

test('a fresh install shows no faults at all', () => {
                                                                             
                                                                            
                                      
  const held = state({
    facts: [
      ...['C1', 'C2', 'C3', 'C4', 'C5', 'C7', 'C8'].map((id) => fact(id, 'COMPUTER', 'true')),
      fact('C6', 'COMPUTER', 'unknown'),
      ...['A1', 'A2', 'A3'].map((id) => fact(id, 'ACCOUNT', 'true')),
      fact('D1', 'DISK', 'true'),
      ...['D3', 'D4', 'D5', 'D6'].map((id) => fact(id, 'DISK', 'unknown')),
      fact('M1', 'MACHINE', 'false'),
      ...['M2', 'M5', 'M6'].map((id) => fact(id, 'MACHINE', 'unknown')),
    ],
    plan: [
      change('C6', 'COMPUTER', { blocked: true, refusal: 'no migrations ship yet' }),
      change('M1', 'MACHINE', { cost: 'spends', confirm: 'rent_pod', starts_hourly: 0.69 }),
      change('D4', 'DISK', { blocked: true, refusal: 'M1 is not true' }),
    ],
    next: 'M1',
  })
  const faults = held.facts.filter((one) => standingOf(one, held) === 'wrong')
  assert.deepEqual(faults.map((one) => one.id), [],
    'a machine with nothing wrong with it was shown errors, which is a '
    + 'support ticket filed by somebody who did nothing wrong')
})

test('a finished group says so plainly and counts what it checked', () => {
                                                   
  const held = state({
    facts: [fact('A1', 'ACCOUNT', 'true'), fact('A2', 'ACCOUNT', 'true')],
  })
  const step = stepsOf(held).find((one) => one.group === 'ACCOUNT')!
  const line = verdictLine(tallyOf(step, held))
  assert.equal(line.standing, 'pass')
  assert.match(line.said, /All 2 checks pass/)
})

test('a group needing attention outranks a group merely having work', () => {
  const held = state({
    facts: [fact('C1', 'COMPUTER', 'false'), fact('C2', 'COMPUTER', 'false')],
    plan: [change('C2', 'COMPUTER')],
  })
  const step = stepsOf(held).find((one) => one.group === 'COMPUTER')!
  const tally = tallyOf(step, held)
  assert.deepEqual([tally.wrong, tally.todo], [1, 1])
  assert.equal(verdictLine(tally).standing, 'wrong',
    'a real fault was summarised as ordinary work')
})

test('a tally counts every fact exactly once', () => {
  const held = state({
    facts: [
      fact('C1', 'COMPUTER', 'true'), fact('C2', 'COMPUTER', 'false'),
      fact('C3', 'COMPUTER', 'unknown'), fact('C4', 'COMPUTER', 'false'),
    ],
    plan: [change('C2', 'COMPUTER'), change('C4', 'COMPUTER', { blocked: true, refusal: 'x' })],
  })
  const step = stepsOf(held).find((one) => one.group === 'COMPUTER')!
  const t = tallyOf(step, held)
  assert.equal(t.pass + t.todo + t.waiting + t.wrong, t.total)
  assert.equal(t.total, 4)
})

test('an empty group says so rather than claiming everything passed', () => {
  const line = verdictLine({ pass: 0, todo: 0, waiting: 0, wrong: 0, total: 0 })
  assert.match(line.said, /Nothing is checked/)
})

test('how long ago it was measured is a measurement, not a guess', () => {
  const held = state({ observed_at: 1_000_000 })
  assert.equal(measuredAgo(held, 1_000_002_000), 'checked just now')
  assert.equal(measuredAgo(held, 1_000_030_000), 'checked 30s ago')
  assert.equal(measuredAgo(held, 1_000_240_000), 'checked 4 min ago')
  assert.equal(measuredAgo(state(), 1_000_000_000), '',
    'a server that did not say when it measured was quoted a time anyway')
})

test('the next instruction is an imperative, not a restatement of the check', () => {
                                                                              
                                                                               
                                                              

             
                                                               

                                                                             
                                                                               
                                                                
  const held = state({
    plan: [change('A4', 'ACCOUNT', { todo: "Put this computer's public key on the account." })],
  })
  assert.equal(nextAction(held)?.todo, "Put this computer's public key on the account.")
})

test('an older server that sends no instruction still renders something', () => {
                                                                       
                                                        
  const held = state({ plan: [change('A4', 'ACCOUNT', { todo: '' })] })
  const next = nextAction(held)!
  assert.equal(next.todo || `${next.question}.`, 'is A4.')
})

test('a measured failure is never described as unmeasured', () => {
                                                                              
                                                                              
                                                                              
                                                                             
                                                                             
  const held = state({
    facts: [fact('D4', 'DISK', 'false'), fact('D5', 'DISK', 'unknown')],
    plan: [change('D4', 'DISK', { blocked: true, refusal: 'D3 is not known' })],
  })
  const waiting = held.facts.filter((one) => standingOf(one, held) === 'waiting')
  assert.equal(waiting.length, 2, 'both are waiting, and neither is an alarm')
  assert.deepEqual(waiting.filter((one) => one.verdict === 'unknown').map((o) => o.id), ['D5'])
  assert.deepEqual(waiting.filter((one) => one.verdict !== 'unknown').map((o) => o.id), ['D4'])
})

test('a frame nobody could have described is never drawn as a fault', () => {
                                                                              
                                                                           
                                                                           
                                                                            
                                                                           
                                                 

                                                                           
                                                                             
                                                                              
                                                                               
  const held = state({
    groups: ['PROOF'],
    facts: [
      fact('P1', 'PROOF', 'true'), fact('P2', 'PROOF', 'true'),
      fact('P3', 'PROOF', 'unknown'), fact('P4', 'PROOF', 'true'),
    ],
    plan: [],
    unknown: ['P3'],
  })
  const step = stepsOf(held).find((one) => one.group === 'PROOF')!
  const tally = tallyOf(step, held)
  assert.equal(tally.wrong, 0,
    'a frame made before this build recorded provenance was drawn as an '
    + 'error, on a screen offering nothing to press about it')
  assert.equal(standingOf(held.facts[2]!, held), 'waiting')
  assert.equal(verdictLine(tally).standing, 'waiting')
})

test('a frame this build failed to describe is still a fault', () => {
                                                                     
                                                                           
                                                
  const held = state({
    groups: ['PROOF'],
    facts: [
      fact('P1', 'PROOF', 'true'), fact('P2', 'PROOF', 'true'),
      fact('P3', 'PROOF', 'false'), fact('P4', 'PROOF', 'true'),
    ],
    plan: [],
  })
  assert.equal(standingOf(held.facts[2]!, held), 'wrong')
})

test('an install held up by something unmeasurable is told what it is', () => {
                                                                           
                                                                               
                                                                           
                                                                               
                                                                 
  const held = state({
    groups: ['PROOF'],
    facts: [
      fact('P1', 'PROOF', 'true'),
      { ...fact('P3', 'PROOF', 'unknown'),
        question: 'the newest frame records how it was made' },
    ],
    plan: [],
    unknown: ['P3'],
  })
  const said = nothingToPress(held)
  assert.ok(!said.includes('checked nothing'),
    `an install that measured everything it could was told it checked `
    + `nothing: ${said}`)
  assert.match(said, /the newest frame records how it was made/,
    'the one thing holding the install up was not named')
})

test('a build that really checked nothing still says so', () => {
  const held = state({ groups: ['PROOF'], facts: [], plan: [], unknown: [] })
  assert.match(nothingToPress(held), /checked nothing/)
})

test('a blocked change speaks for itself rather than being summarised', () => {
  const held = state({
    facts: [fact('D4', 'DISK', 'false')],
    plan: [change('D4', 'DISK', { blocked: true, refusal: 'M1 is not true' })],
  })
  assert.match(nothingToPress(held), /M1 is not true/)
})

test('nothing is said when there is something to press', () => {
  const held = state({ plan: [change('M1', 'MACHINE')] })
  assert.equal(nothingToPress(held), '',
    'a screen with a button on it was also told nothing could be done')
})
