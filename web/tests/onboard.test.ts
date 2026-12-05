                                                                               
  
                                            
  
                                                                       
                                                                             
                                                                          
                                                                             
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

import { branchChosen, isSettled, studioOffered, verdictEarned } from '../src/onboard/earned.ts'
import { steadyAnchor } from '../src/onboard/look.ts'
import type { Field, Stage } from '../src/onboard/wire.ts'

function field(name: string, over: Partial<Field> = {}): Field {
  return {
    name,
    label: name,
    control: 'text',
    secret: false,
    value: '',
    state: 'not set',
    placeholder: '',
    options: [],
    optional: false,
    shadowed: [],
    ...over,
  }
}

function stage(over: Partial<Stage> = {}): Stage {
  return {
    id: 'renderer',
    n: 2,
    label: 'The renderer',
    question: 'Is there something that can render a frame?',
    state: 'current',
    headline: 'renderer unreachable at http://127.0.0.1:8188',
    checks: [],
    fields: [],
    actions: [],
    modes: [
      { id: 'local', label: 'I already run ComfyUI', detail: '' },
      { id: 'rented', label: 'Rent a GPU by the hour', detail: '' },
    ],
    mode: '',
    blocked_by: '',
    resettable: true,
    ...over,
  }
}

test('a step whose branch is unpicked shows nothing about the machine', () => {
  assert.equal(branchChosen(stage()), false)
  assert.equal(verdictEarned(stage(), false), false)
})

test('picking a branch does not earn a verdict -- the reported bug', () => {
                                                                          
                                                                            
               
                                                                             
                                                            
  const rented = stage({ mode: 'rented', fields: [field('RUNPOD_API_KEY')] })
  assert.equal(branchChosen(rented), true, 'the box may be drawn')
  assert.equal(verdictEarned(rented, false), false, 'and nothing else may be')
})

test('the same, on the branch that asks for an address', () => {
  const local = stage({ mode: 'local', fields: [field('COMFY_URL')] })
  assert.equal(verdictEarned(local, false), false)
})

test('an optional box does not keep a verdict waiting', () => {
                                                                         
                                                                         
                                                         
  const local = stage({
    mode: 'local',
    fields: [field('COMFY_URL'), field('COMFY_TOKEN', { optional: true })],
  })
  assert.equal(verdictEarned(local, false), false)
  assert.equal(verdictEarned(local, true), true)
})

test('acting on the step earns the verdict, failing or not', () => {
  const local = stage({ mode: 'local', fields: [field('COMFY_URL')] })
  assert.equal(verdictEarned(local, true), true)
})

test('a value already stored earns it without being touched again', () => {
                                                                             
                                                                            
                                                                             
                                                                           
                                                                          
  const local = stage({
    mode: 'local',
    fields: [field('COMFY_URL', { value: 'http://renderer.invalid:8188', state: 'set' })],
  })
  assert.equal(verdictEarned(local, false), true)
})

test('a step with nothing to configure always reports what it measured', () => {
                                                                              
                                                                            
                          
  const machine = stage({ id: 'machine', modes: [], mode: '', fields: [] })
  assert.equal(branchChosen(machine), true)
  assert.equal(verdictEarned(machine, false), true)
})

test('choosing a branch does not mark the step as acted on', () => {
                                                                        
                                                                     
                                                                            
                                                                     

                                                                      
                                                                            
                                                                      
                              
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  const handler = /const choose = [^\n]*\n/.exec(source)
  assert.ok(handler !== null, 'the choose handler moved; this test must follow it')
  assert.ok(
    !handler[0].includes('setActed'),
    'picking a branch configures nothing, so it cannot earn a verdict',
  )
  for (const name of ['saveNow', 'runNow']) {
                                                                           
                                                                             
    const other = new RegExp(`const ${name} = [\\s\\S]{0,240}?\\n  \\}?\\n`).exec(source)
    assert.ok(other !== null && other[0].includes('setActed'),
      `${name} stores or runs something, so it must earn the verdict`)
  }
})

test('a settled step says what it found without being asked twice', () => {
                                                                               
                                                                             
                                                                            
                                                          
  const machine = stage({
    id: 'machine',
    modes: [],
    mode: '',
    state: 'done',
    headline: 'Everything this machine needs is installed and writable.',
    fields: [field('FARM_DATA')],
  })
  assert.equal(isSettled(machine), true)
  assert.equal(verdictEarned(machine, false), true)
})

test('degraded counts as settled -- an unfilled slot is not a dead end', () => {
  const stocked = stage({ id: 'stocked', modes: [], mode: '', state: 'degraded' })
  assert.equal(isSettled(stocked), true)
  assert.equal(verdictEarned(stocked, false), true)
})

test('an unsettled step still waits for the operator', () => {
                                                                              
                                                  
  const local = stage({ mode: 'local', state: 'current', fields: [field('COMFY_URL')] })
  assert.equal(isSettled(local), false)
  assert.equal(verdictEarned(local, false), false)
})

test('a secret is not typed into a plain box', () => {
                                                                              
                                                                              
                                                                              
                                    
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(source.includes('secret={field.secret}'),
    'the field knows which of its boxes are credentials; the walk must ask')
})

test('the remedy keeps the line breaks the server composed', () => {
                                                                               
                                                                              
                         
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(source.includes("whiteSpace: 'pre-wrap'"),
    'a remedy composed as lines has to be printed as lines')
})

test('the last screen offers no link back to the beginning', () => {
                                                                              
                                                                              
                                                                         
                 
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(!/href="\/"/.test(source),
    'there is no library screen in this build, so nothing may offer to open one')
})

test('the ladder is never re-requested after a failure', () => {
                                                                               
                                                                             
                                                                             
                                                                               
                                                                             
                                                   
  const source = readFileSync(
    new URL('../src/onboard/wire.ts', import.meta.url), 'utf8')
  assert.ok(!/for\s*\(let attempt/.test(source),
    'this endpoint probes the renderer; one request, no retry')
})

test('one failed reload does not replace a screen that has content', () => {
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(source.includes("failing !== '' && ladder === null"),
    'a blip mid-session must leave the step on screen rather than declaring '
    + 'the product dead')
})

test('a text box is no wider than the cards above it', () => {
                                                                               
                                                                          
                                                                         
                
  const source = readFileSync(
    new URL('../src/onboard/parts.tsx', import.meta.url), 'utf8')
  assert.ok(source.includes("boxSizing: 'border-box'"),
    'a percentage width with padding needs border-box or it overflows')
})



test('the walk starts at the beginning and never skips a step', () => {
                                                                              
                                                                           
                                                                           
                                                                         
               
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(!source.includes('findIndex((one) => !settled(one))'),
    'landing past a settled step is what made BACK show unseen screens')
})

test('a settled step does not print instructions', () => {
                                                                           
                                                                          
                                                                              
                                                           
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(/const fix = done\s*\n?\s*\?\s*\[\]/.test(source),
    'a remedy is for something to fix; a settled step has nothing')
})

                                                                       
                                                                             
                                                                              
                                                                            
                                            
                                                                              
                                                                         
                                                                              

test('saving a value and pressing CHECK asks the check again', () => {
                                                                              
                                                                          
                                                                             
                                                                      
                                                                        
                                                                           
                                                           
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  const save = /onSave=\{\(values, then\)[\s\S]*?\n      \)\}/.exec(source)
  assert.ok(save !== null, 'the save handler moved; this test must follow it')
  assert.ok(save[0].includes("then.kind === 'reload'"),
    'a reload after a save has to re-ask this card, not go to `perform`')
  assert.ok(save[0].includes('askAhead'),
    'and re-asking means the check endpoint, which is what drew the rows')
})

test('a credential box says where the credential is made', () => {
                                                                          
                                                              
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(source.includes('where={field.where}'),
    'the server names the page; the box has to draw it')
})

test('a stored value stops being a draft, so CHECK becomes CONTINUE', () => {
                                                                             
                                                                            
                                                                             
                                                                               
                                                             

                                                                            
                                                                      
                                                                           
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  const save = /const saveNow = [\s\S]*?\n  \}\n/.exec(source)
  assert.ok(save !== null, 'the save handler moved; this test must follow it')
  assert.ok(save[0].includes('setDraft({})'),
    'a value the server has stored is not a draft any more')
  assert.ok(/if \(kept\)/.test(save[0]),
    'and a REFUSED save keeps it, or a typed address is thrown away with an '
    + 'error printed where it used to be')
})

test('the walk polls the jobs the server names, not three it remembers', () => {
                                                                        
                                                                            
                                                                            
                                                      
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(!source.includes("['provision', 'download']"),
    'a hardcoded job list is how `stock` came to be invisible')
  assert.ok(source.includes('ladder?.jobs'),
    'the server owns the list of job kinds')
})

test('every job kind is asked after, not the first one that answers', () => {
                                                                       
                                                                          
                                                                           
                                                                            
                                                

                                                                         
                                                                              
                                                                               
                                                              
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  const ask = /const ask = async \(\): Promise<void> => \{[\s\S]*?\n    \}\n/
    .exec(source.slice(source.indexOf('const answered')- 400))
  assert.ok(ask !== null, 'the job poller moved; this test must follow it')
  assert.ok(source.includes('const answered: JobState[] = []'),
    'every kind has to be collected before one of them is chosen')
  assert.ok(source.includes("answered.find((one) => one.state === 'failed' && one.earlier !== true)"),
    'a failure must be reachable even when an earlier kind finished')
  assert.ok(source.includes("working.state === 'failed' && working.earlier !== true"),
    'a failure saved by an earlier server process must not take over the first screen')
  assert.ok(source.includes("one.earlier === true && one.outdated !== true")
    && source.includes('<LastAttempt'),
    'it stays readable inside the page, unless an earlier version wrote it')
  assert.ok(source.includes('notice={note}'), 'the note sits in the page column, not above the page')
  assert.ok(!/if \(seen\.state !== 'none'\) \{[\s\S]{0,400}?return\n/.test(source),
    'returning inside the loop is what hid `stock` behind `provision`')
})

test('a provider that could not be asked is not a machine that is not there', () => {
                                                                             
                                                                               
                                                                          
                                                            
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(source.includes('if (!seen.asked)'),
    'the corner must keep what it last knew when the provider cannot be asked')
})

test('every screen sits under something that catches a render crash', () => {
                                                                              
                                                                            
                                                                               
                                                 
  const source = readFileSync(
    new URL('../src/main.tsx', import.meta.url), 'utf8')
  assert.ok(source.includes('<Boundary'),
    'the tree must be wrapped or a thrown render is a blank screen')
  assert.ok(source.includes('onUncaughtError') && source.includes('onCaughtError'),
    "React 19's own root hooks are how a caught crash still reaches the trace")
  const boundary = readFileSync(
    new URL('../src/Boundary.tsx', import.meta.url), 'utf8')
  assert.ok(boundary.includes('getDerivedStateFromError'),
    'a boundary that does not derive state from the error renders nothing')
  assert.ok(boundary.includes('CASTDEN_TRACE=1'),
    'the screen has to say what to run to produce something worth sending')
})

test('nothing a person reads is thrown away without being recorded', () => {
                                                                       
                                                                             
                                                                             
                                                                   

                                                                          
                                                                           
                                                                            
                                                                              
                            
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(!/catch \{ \/\* the ladder's own/.test(source),
    'a swallowed failure must at least reach the trace')
  for (const named of ['preflight_failed', 'pod_poll_failed',
                       'job_poll_failed']) {
    assert.ok(source.includes(named), `${named} is not recorded anywhere`)
  }
})

test('a job that succeeds is shown, not silently dropped', () => {
                                                                              
                                                                              
                                                                            
                                                         

                                                                               
                                                                             
                                                                     

                                                                            
                                                                              
               
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(source.includes("if (one.state === 'done') finished.push(one)"),
    'a job ending while this page watched has to be captured')
  assert.ok(source.includes('const showingEnded = ended[0]'),
    'and drawn')
  assert.ok(source.includes('if (showingEnded !== undefined) {'),
    'and drawn, above the walk, like a running job and a failed one')
  assert.ok(/const finished = job\.state === 'done'/.test(source),
    'Working needs the third state, not two')
  assert.ok(source.includes("'CARRY ON'"),
    'a finished job is dismissed by pressing on, never by the job ending')
})

test('a completion screen is a transition, not a stored state', () => {
                                                                             
                                                                             
                                                                         
                                                                          
                                            
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(source.includes('wasRunning.current[one.kind]'),
    'the previous running-ness has to be remembered to see a transition')
  assert.ok(source.includes('const before = wasRunning.current[one.kind] === true'),
    'read before it is overwritten, or every poll looks like a transition')
  assert.ok(!/working\.state === 'done'/.test(source),
    'a stored done state would greet every page load with a stale completion')
})

test('the job that ended is the one asked about, not the one on screen', () => {
                                                                     

                                                                            
                                                                           
                                                                             
                                                                        
                                                                  

                                                                              
                                                                            
                                                             
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(source.includes('for (const one of answered) {'),
    'every kind that answered has to be checked, not just the one drawn')
  assert.ok(!source.includes('wasRunning.current[showing.kind]'),
    'testing the transition against the DISPLAYED job is the bug itself')
  assert.ok(source.includes('wasRunning.current[one.kind]'),
    'the check belongs on each answered kind')
})

test('two jobs finishing in one tick both survive', () => {
                                                                          
                       

                                                                           
                                                                             
                                                                             
                                                                     
                                                                        

                                                                              
                        
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(!/justDone/.test(source),
    'a single slot cannot hold two completions')
  assert.ok(source.includes('const finished: JobState[] = []'),
    'every kind that ended has to be collected')
  assert.ok(/useState<JobState\[\]>\(\[\]\)/.test(source),
    'and held as a queue, not as one')
                                                                          
                                                                       
  assert.ok(source.includes("waiting.filter((one) => one.kind !== kind)"),
    'dismissing one must not discard the rest')
                                                                 
  assert.ok(source.includes('!waiting.some((held) => held.kind === one.kind)'),
    'a kind already waiting must not be enqueued again')
})

test('a queued completion admits there is another behind it', () => {
                                                                           
                                                         
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(source.includes('MORE)`'),
    'the count of what is still queued belongs on the control that shows it')
})

test('a browser event carries the time it happened, not the time it arrived', () => {
                                                                             
                                                                         
                                                                               
                                                                    
  const source = readFileSync(
    new URL('../src/trace.ts', import.meta.url), 'utf8')
  const push = /HELD\.push\(\{[\s\S]*?\}\)/.exec(source)
  assert.ok(push !== null, 'the buffer push moved; this test must follow it')
  assert.ok(push[0].includes('at: new Date().toISOString()'),
    'the stamp has to be taken where the event happens')
})

test('the completion screen composes no opinion of its own', () => {
                                                                             
                                                                               
                                                          
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  const done = /function Done\(\{ job \}[\s\S]*?\n\}/.exec(source)
  assert.ok(done !== null, 'Done() moved; this test must follow it')
  assert.ok(done[0].includes("job.result['said']"),
    "the sentence is the server's own, printed as it came")
  for (const invented of ['Success', 'Great', 'All good', 'Everything worked']) {
    assert.ok(!done[0].includes(invented),
      `"${invented}" is a verdict this side is not entitled to reach`)
  }
})

test('every failure is copyable, in one press', () => {
                                                                             
                                                                             
                                                                            
                                                      
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(!/said !== '' && <Status tone="trouble">\{said\}<\/Status>/.test(source),
    'an error a person can only read is an error I have to ask six questions about')
  assert.equal((source.match(/<Trouble\b/g) ?? []).length, 2,
    'both failure paths: a card that refused, and a job that died')

  const parts = readFileSync(
    new URL('../src/onboard/parts.tsx', import.meta.url), 'utf8')
  assert.ok(parts.includes('navigator.clipboard.writeText'),
    'one press, not a text selection')
  assert.ok(parts.includes("setState('failed')"),
    'a clipboard the browser refuses must fall back to text on screen')
  assert.ok(parts.includes('Your keys are not included.'),
    'somebody about to paste a diagnostic into a message needs telling')
})

test('a refresh mid-install finds the install, not the welcome screen', () => {
                                                                            
                                                                              
                                                                        
                                                                          
                          
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  const working = source.indexOf('working.running || (working.state')
  const welcome = source.indexOf('if (!started) return')
  assert.ok(working > 0 && welcome > 0, 'both branches must exist')
  assert.ok(working < welcome,
    'work in flight outranks an offer to begin')
                                                                        
                                                                              
                                                                          
                                        
  const found = source.indexOf('const showing = answered.find')
  assert.ok(found > 0, 'the job poller moved; this test must follow it')
  assert.ok(source.indexOf('setStarted(true)', found) > found,
    'finding a job means this is not a first run')
  assert.ok(source.indexOf('if (showing === undefined) { setWorking(null); return }',
                           found) > found,
    'and finding none is the only path that leaves `started` alone')
})

test('a long rung says what it waits up to, and never guesses', () => {
                                                                          
                                                                           
                                 
  const parts = readFileSync(
    new URL('../src/onboard/parts.tsx', import.meta.url), 'utf8')
  assert.ok(parts.includes('waits up to'),
    'the budget is scale; without it minute eleven of thirty reads as stuck')
  assert.ok(/budget !== undefined && budget >= 120/.test(parts),
    'a short rung with a limit does not need a sentence about it')
})

test('the elapsed clock is behind everything and cannot be clicked', () => {
  const parts = readFileSync(
    new URL('../src/onboard/parts.tsx', import.meta.url), 'utf8')
  const ticker = /export function Ticker[\s\S]*?\n\}/.exec(parts)
  assert.ok(ticker !== null, 'the ambient clock moved; this test must follow it')
  assert.ok(ticker[0].includes("pointerEvents: 'none'"),
    'ambience must never take a press meant for a control')
  assert.ok(ticker[0].includes('rgba(255, 255, 255, 0.04)'))
  assert.ok(ticker[0].includes('useSteadySeconds'),
    'the digits come from one steady clock, never from each answer')
})

test('a new installation is not offered Studio before it has a renderer', () => {
  const fresh = [
    stage({ id: 'machine', state: 'done', modes: [] }),
    stage({ id: 'renderer', state: 'current', mode: 'rented' }),
    stage({ id: 'stocked', state: 'blocked', modes: [] }),
    stage({ id: 'first', state: 'todo', modes: [] }),
  ]
  assert.equal(studioOffered(fresh), false, 'OPEN STUDIO would skip the keys and the rental')
  const rendering = fresh.map((one) => one.id === 'renderer' ? stage({ ...one, state: 'done' }) : one)
  assert.equal(studioOffered(rendering), true)
  const released = fresh.map((one) => one.id === 'first' ? stage({ ...one, state: 'done' }) : one)
  assert.equal(studioOffered(released), true, 'a library that has drawn a picture keeps its way back')
  assert.equal(studioOffered(fresh, 'writer'), true, 'the writer entry comes from Studio')
})

test('setup says how to start Castmaker next time, with the command people use', () => {
  const source = readFileSync(new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  const launcher = readFileSync(new URL('../../scripts/lib/bootstrap.mjs', import.meta.url), 'utf8')
  assert.ok(!source.includes('npm run dev'), 'that command is for people changing the code')
  const finished = /function Finished[\s\S]*?\n\}\n/.exec(source)
  assert.ok(finished !== null, 'the last setup screen moved; this test must follow it')
  assert.ok(finished[0].includes('npm start'))
  assert.ok(finished[0].includes('/docs/user-guide/cheat-sheet/'))
  assert.ok(launcher.includes('Next time, run npm start'))
})

test('setup scrolls in its own area, because the Studio stylesheet turns off page scrolling', () => {
  const main = readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8')
  const catalog = readFileSync(new URL('../src/catalog/styles.css', import.meta.url), 'utf8')
  const frame = readFileSync(new URL('../src/onboard/Frame.tsx', import.meta.url), 'utf8')
  const crash = readFileSync(new URL('../src/Boundary.tsx', import.meta.url), 'utf8')
  assert.match(catalog, /body \{[^}]*overflow: hidden/, 'if the page scrolls again, setup can use it instead')
  const rule = /\.castden-screen--setup \{[^}]*\}/.exec(main)
  assert.ok(rule !== null, 'a setup screen taller than the window hides its button')
  assert.match(rule[0], /overflow-y: auto/)
  assert.match(rule[0], /height: 100dvh/, 'Help floats, so a screen is as tall as the window')
  assert.ok(!frame.includes('100vh'), 'the frame takes its height from the screen around it')
  assert.match(frame, /flex: '1 0 auto',\s*boxSizing: 'border-box'/, 'a short screen fills the area and forces no scroll')
  assert.match(frame, /parentElement\?\.scrollTo\(0, 0\)/, 'each new screen opens at its top')
  assert.match(crash, /height: '100vh',\s*overflowY: 'auto'/, 'the crash report has to be readable too')
})

test('every setup screen leaves the same space under its last control', () => {
  const frame = readFileSync(new URL('../src/onboard/Frame.tsx', import.meta.url), 'utf8')
  const source = readFileSync(new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(frame.includes(`padding: '0 28px 56px'`))
  assert.ok(frame.includes(`padding: '32px 0 0'`), 'a second bottom padding would make screens without a footer differ')
  assert.ok(!frame.includes('paddingBottom: 40'), 'a second bottom padding would make screens with a footer differ')
  const finished = /<Finished[\s\S]*?<\/>/.exec(source)
  assert.ok(finished !== null && finished[0].includes('onStudio={onStudio}'))
})

test('the machine pill sits level with the job dock in the dock\'s own style', () => {
  const pill = readFileSync(new URL('../src/MachinePill.tsx', import.meta.url), 'utf8')
  const dock = readFileSync(new URL('../src/catalog/components/JobDock.tsx', import.meta.url), 'utf8')
  const main = readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8')
  assert.ok(pill.includes("...systemPill, position: 'fixed', right: 14, bottom: 14"))
  assert.ok(dock.includes('style={systemPill}') && dock.includes('bottom: 14'))
  assert.ok(main.includes('<MachinePill '), 'one pill, drawn by the shell, on every screen')
  assert.ok(/@media \(max-width: 720px\) \{ \.machine-pill-detail \{ display: none; \}/.test(main))
})

test('the clock never steps back when the server answers a moment behind it', () => {
  const start = 1_000_000
  let anchor = start
  for (const [now, seconds] of [[start + 7900, 7.2], [start + 9400, 8.7], [start + 10_900, 10.2]] as const) {
    anchor = steadyAnchor(anchor, seconds, now)
    assert.equal(anchor, start, 'an answer within the slack leaves the clock alone')
  }
})

test('the clock follows the server after a refresh or a new job', () => {
  const start = 1_000_000
  assert.equal(steadyAnchor(start, 300, start + 10_000), start + 10_000 - 300_000)
})

test('every step shows how long it usually takes and the current one pulses', () => {
  const parts = readFileSync(new URL('../src/onboard/parts.tsx', import.meta.url), 'utf8')
  assert.ok(parts.includes('detail?.expect'), 'the walk publishes it; the screen has to show it')
  assert.ok(parts.includes('className="onboard-here"') && parts.includes('@keyframes onboard-here'))
  assert.ok(parts.includes('prefers-reduced-motion'), 'a pulse must respect the system setting')
})

test('a wait for stock counts down to its next check', () => {
  const parts = readFileSync(new URL('../src/onboard/parts.tsx', import.meta.url), 'utf8')
  assert.ok(parts.includes('Next check in') && parts.includes('detail?.check_every'))
})

test('stopping the machine during a running setup asks first', () => {
  const pill = readFileSync(new URL('../src/MachinePill.tsx', import.meta.url), 'utf8')
  assert.ok(pill.includes('if (seen?.setup_running) setAsking(true); else stop()'),
    'with no setup running, STOP still acts at once, because it ends a charge')
  assert.ok(pill.includes("t('machine.stop_setup_warn')") && pill.includes("t('machine.keep_going')"))
})

test('the last setup screen keeps OPEN STUDIO with its page and starts Studio fresh once per setup', () => {
  const source = readFileSync(new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  const handoff = readFileSync(new URL('../src/onboard/StudioHandoff.tsx', import.meta.url), 'utf8')
  const finished = source.slice(source.indexOf('function Finished('))
  assert.ok(finished.includes('OPEN STUDIO'), 'the button belongs in the page footer, not in a strip under the page')
  assert.ok(!source.includes('<StudioHandoff onStudio={onStudio} last />'))
  assert.ok(finished.includes("freshStudioStart(disk !== '' ? disk : 'finished')"),
    'a machine restart renders a new frame, and must not ask for the notice again')
  for (const key of ['castden.pages', 'castden.first_use_notice.accepted', 'castden.first_steps']) {
    assert.ok(handoff.includes(key), `${key} would survive into a finished setup`)
  }
  assert.ok(handoff.includes('localStorage.getItem(FINISHED_KEY) === mark'),
    'coming back through setup later must not reset the page or ask again')
})

test('while something renders the dock advises starting more work, and the advice can be dismissed', () => {
  const dock = readFileSync(new URL('../src/catalog/components/JobDock.tsx', import.meta.url), 'utf8')
  assert.ok(dock.includes('rendering > 0 && !tipGone') && dock.includes("t('job.keep_busy'"))
  assert.ok(dock.includes('KEEP_BUSY_KEY'))
})

test('Help and the report live in the machine panel and take no row', () => {
  const pill = readFileSync(new URL('../src/MachinePill.tsx', import.meta.url), 'utf8')
  const frame = readFileSync(new URL('../src/onboard/Frame.tsx', import.meta.url), 'utf8')
  const filters = readFileSync(new URL('../src/catalog/components/FilterBar.tsx', import.meta.url), 'utf8')
  assert.ok(pill.includes('href="/docs/user-guide/"') && pill.includes("t('machine.help')"))
  assert.ok(!pill.includes('height: 36'), 'a row here pushes every screen down')
  assert.ok(frame.includes('left: 14,'), 'the version keeps clear of the pill')
  assert.ok(filters.includes('bottom: 46') && !filters.includes('bottom: 34'), 'the filter button sits above the pill')
})

test('a hero that could not be launched leaves no blank card behind, and the typed text stays in the dialog', () => {
  const dialog = readFileSync(new URL('../src/catalog/components/NewCardDialog.tsx', import.meta.url), 'utf8')
  assert.ok(dialog.includes('await api.del(`/api/cards/${cardId}`)'))
  assert.equal(dialog.split('produceOrRemove(').length - 1, 4, 'every dialog launches through it, the variation too')
  assert.ok(!dialog.includes('await api.post(`/api/cards/${created.id}/produce`'))
})

test('Studio shows the machine from the pill and has no strip of its own', () => {
  const app = readFileSync(new URL('../src/catalog/App.tsx', import.meta.url), 'utf8')
  assert.ok(!app.includes('MachineStrip'))
  const pill = readFileSync(new URL('../src/MachinePill.tsx', import.meta.url), 'utf8')
  assert.ok(pill.includes("api.post('/api/setup/tasks', { kind: 'set_up_renderer', confirm: 'set_up_renderer' })"), 'it starts from where you are')
})

test('a render waiting on a stopped machine starts it from the Studio, never from setup', () => {
  const pill = readFileSync(new URL('../src/MachinePill.tsx', import.meta.url), 'utf8')
  const api = readFileSync(new URL('../src/catalog/api.ts', import.meta.url), 'utf8')
  const store = readFileSync(new URL('../src/catalog/store.tsx', import.meta.url), 'utf8')
  const onboard = readFileSync(new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  assert.ok(pill.includes('startsItself(seen, screen, arrivedNow, startedFor.current)'))
  assert.ok(!pill.includes('waitingBefore'), 'the panel no longer opens by itself on queued work')
  const main = readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8')
  assert.ok(main.includes("<MachinePill screen={studio ? 'studio' : 'setup'}"), 'the pill knows which screen is showing')
  assert.ok(!api.includes('MACHINE_STOPPED') && !store.includes('MACHINE_STOPPED'), 'no render is refused for it any more')
  assert.ok(onboard.includes("one.action?.id === 'set_up_renderer'"), 'OPEN SETUP lands on the screen that rents')
  assert.ok(onboard.includes('window.addEventListener(MACHINE_CHANGED, look)'), 'a start from the pill shows on the setup page too')
  assert.ok(onboard.includes('BACK TO STUDIO'), 'a restart never holds you on its progress')
})

test('setup opens Studio by itself only when every setup stage is settled', () => {
  const main = readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8')
  assert.ok(main.includes('if (!allWalkStagesSettled(ladder)) return'), 'a setup still showing a current step is never left')
  assert.ok(!main.includes('setupFinishedOnce'), 'one frame long ago is not a finished setup')
  assert.ok(main.includes('jobs.some((one) => one.running)'), 'a refresh during a restart stays on its progress')
  assert.ok(main.includes("one.state === 'queued' || one.state === 'running'"), 'the heartbeat reads the jobs the route returns')
})

test('a report can be copied from any screen without a terminal', () => {
  const help = readFileSync(new URL('../src/MachinePill.tsx', import.meta.url), 'utf8')
  assert.ok(help.includes("fetch('/api/setup/report')") && help.includes('navigator.clipboard.writeText'))
})

