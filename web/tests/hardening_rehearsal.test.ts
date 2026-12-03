                                                                                  
  
                                                        
  
                                                                             
                                                                            
                                                                              
                                                                      
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

function onboardSource(): string {
  return readFileSync(new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
}
function mainSource(): string {
  return readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8')
}

test('the banner is derived once, straight from the ladder', () => {
  const source = onboardSource()
  assert.ok(source.includes("const banner = ladder !== null && ladder.simulating ? <RehearsalBanner /> : null"),
    'one source of truth for the banner, not a copy composed per screen')
})

test('the rehearsal banner is on every screen the walk can show', () => {
  const source = onboardSource()
  const banners = source.match(/\{banner\}/g) ?? []
  assert.ok(banners.length >= 6, `only found ${banners.length} uses of {banner}; this test must follow it`)
  assert.ok(!source.includes('{watch}'), 'the machine is drawn once, by the pill in the shell')
})

test('Ladder carries simulating as a real field, not bolted on separately', () => {
  const source = readFileSync(new URL('../src/onboard/wire.ts', import.meta.url), 'utf8')
  const ladder = /export interface Ladder \{[\s\S]*?\n\}/.exec(source)
  assert.ok(ladder !== null, 'the Ladder interface moved; this test must follow it')
  assert.ok(/simulating: boolean/.test(ladder[0]))
})

                                                                              
                                                                             
                                                                               

test('the heartbeat checks document.visibilityState before every beat', () => {
  const source = mainSource()
  const beat = /const beat = async \(\): Promise<void> => \{[\s\S]*?\n  \}/.exec(source)
  assert.ok(beat !== null, 'the heartbeat body moved; this test must follow it')
  assert.ok(beat[0].includes("document.visibilityState !== 'visible'"),
    'a hidden tab must send nothing, so the 15-minute idle release still happens')
  assert.ok(beat[0].includes('return'),
    'the visibility check has to actually stop the beat, not just read it')
})

test('the heartbeat posts to the lease endpoint with no confirm word', () => {
  const source = mainSource()
  assert.ok(source.includes("api.post('/api/setup/pod/lease', {})"),
    'renewal is bounded by the fixed deadline; nothing here needs a typed word')
})

test('a 409 or a network failure from the heartbeat is swallowed, not shown', () => {
  const source = mainSource()
  const beat = /const beat = async \(\): Promise<void> => \{[\s\S]*?\n  \}/.exec(source)
  assert.ok(beat !== null)
  assert.ok(beat[0].includes('.catch(') && beat[0].includes('heartbeat_failed'),
    'a failed renewal must still reach the trace, even though nothing is shown')
  assert.ok(!/setSaid|setMachine|throw/.test(beat[0]),
    'the heartbeat is background work; it must never surface an error on screen')
})

test('the heartbeat runs every five minutes, one interval only, guarded against a double mount', () => {
  const source = mainSource()
  assert.ok(source.includes('const HEARTBEAT_MS = 5 * 60 * 1000'))
  assert.ok(source.includes('window.setInterval(() => { void beat() }, HEARTBEAT_MS)'))
  assert.ok(source.includes('let heartbeatArmed = false'),
    'a module-level guard is what survives the mount/unmount/mount StrictMode does in development')
  const guard = /function startHeartbeat\(\): \(\) => void \{[\s\S]*?\n\}/.exec(source)
  assert.ok(guard !== null, 'startHeartbeat moved; this test must follow it')
  assert.ok(guard[0].includes('if (heartbeatArmed) return'),
    'a second call while one is already running must be a no-op')
  assert.ok(guard[0].includes('heartbeatArmed = false'),
    'the cleanup must release the guard, or a real remount could never re-arm')
})

test('an untouched tab with nothing working does not renew the lease', () => {
  const source = mainSource()
  assert.ok(source.includes('const IDLE_WINDOW_MS = 14 * 60 * 1000'))
  assert.ok(source.includes('if (!working && Date.now() - usedAt > IDLE_WINDOW_MS) return'),
    'the lease is renewed only for queued or running work, or recent use')
})

test('the heartbeat is started once, at the application root, not per screen', () => {
  const source = mainSource()
  assert.ok(source.includes('useEffect(() => startHeartbeat(), [])'),
    'mounted above screen/entry so switching from setup to Studio does not stop it')
})

                                                                              
                                                                             
                     
                                                                               

test('an explicit ?view= always wins over the settled-install redirect', () => {
  const source = mainSource()
  const effect = /if \(entry === 'writer'\) return\s*\n\s*if \(new URLSearchParams\(window\.location\.search\)\.has\('view'\)\) return/
  assert.ok(effect.test(source),
    'a query string the operator (or a link) set on purpose must not be overridden')
})

test('allWalkStagesSettled checks exactly the four walked stages', () => {
  const source = mainSource()
  assert.ok(source.includes("const WALK_STAGES = ['machine', 'renderer', 'stocked', 'first'] as const"))
  assert.ok(source.includes('WALK_STAGES.every((id) => isSettled(byId.get(id)))'),
    'degraded counts as settled here exactly as it does inside the walk itself')
})

test('the redirect fires once on mount and never on a later render', () => {
  const source = mainSource()
  const effect = /useEffect\(\(\) => \{\s*if \(entry === 'writer'\) return[\s\S]*?\}, \[\]\)/.exec(source)
  assert.ok(effect !== null)
  assert.ok(effect[0].includes("navigate('studio')"))
})
