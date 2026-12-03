                                                                            
  
                                                           
  
                                                                           
                                                                              
                                                                 
  
                                                                               
                                                                              
                                                                               
                                                                          
                                                                       
                                                              
  
                                                                              
                                                                              
                                                                            
                                          
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), '../src')

                                                                               
function reachableFromEntry(): Map<string, string> {
  const seen = new Map<string, string>()
  const queue = [join(SRC, 'main.tsx')]
  while (queue.length > 0) {
    const path = queue.shift()!
    if (seen.has(path)) continue
    let body: string
    try {
      body = readFileSync(path, 'utf8')
    } catch {
      continue
    }
    seen.set(path, body)
    for (const found of body.matchAll(/from\s+['"](\.[^'"]+)['"]/g)) {
      const base = resolve(dirname(path), found[1]!)
      const imported = [base, `${base}.tsx`, `${base}.ts`, join(base, 'index.tsx')]
        .find(candidate => existsSync(candidate))
      if (imported) queue.push(imported)
    }
  }
  return seen
}

test('the entry point mounts the guided installer, and only that one', () => {
                                                                  
                                                                             
                                                                      
                                                                             
                                                                         
  const main = readFileSync(join(SRC, 'main.tsx'), 'utf8')
  assert.match(main, /query\.get\('view'\) === 'studio' \? 'studio' : 'setup'/,
    'Studio needs explicit selection; setup is the default journey.')
  assert.match(main, /return <Onboard cameFrom=\{cameFrom\} onStudio=/,
    'The guided installer is what a fresh checkout opens on.')
  assert.match(main, /if \(screen === 'studio'\) \{\s*return <CatalogStudio onSetup=/)
  assert.doesNotMatch(main, /SetupExperience|'advanced'/,
    'One installer. A second setup screen behind a query string is how the first one goes dark.')
})

test('Studio retains its complete catalogue editors and browsing surfaces', () => {
  const files = reachableFromEntry()
  for (const component of ['CardWall', 'CardView', 'OutfitDrawer', 'ScenesBoard',
    'SetView', 'SceneDrawer', 'ImageDrawer', 'Gallery', 'JobDock', 'DropIn',
    'Showcase', 'SettingsPage', 'SoulEditor', 'AddShotDialog', 'RecipePicker']) {
    assert.ok(files.has(join(SRC, 'catalog', 'components', `${component}.tsx`)),
      `${component} must remain reachable from the application, including when onboarding changes.`)
  }
  assert.equal(files.has(join(SRC, 'studio', 'Studio.tsx')), false,
    'The separate reduced Studio is superseded by the complete catalogue experience.')
})

test('the shipped screen has somewhere to type a credential', () => {
                                                                           
                                                                      
  const files = reachableFromEntry()
  const typing = [...files].filter(([, body]) =>
    /<input\b/.test(body) || /<textarea\b/.test(body))
  assert.ok(typing.length > 0,
    'nothing the entry point can reach renders a text input, so there is no '
    + 'way to enter a RunPod key, a Civitai token, or anything else')
})

test('the shipped screen can offer the choice between renting and a local renderer', () => {
  const files = reachableFromEntry()
  const forked = [...files].some(([, body]) => /\bmodes\b/.test(body))
  assert.ok(forked,
    'nothing reachable from the entry point reads the renderer modes, so an '
    + 'operator who already runs ComfyUI is offered no way to say so')
})

test('the shipped screen can stop a machine that is billing', () => {
  const files = reachableFromEntry()
  const stops = [...files].some(([, body]) =>
    /stopPod|onStop|setup\/pod\/stop/.test(body))
  assert.ok(stops,
    'nothing reachable from the entry point can stop a pod, so the only way '
    + 'to end a machine that bills by the hour is a terminal')
})

test('nothing reachable from the entry point is orphaned by accident', () => {
                                                                         
                                                                         
                                                                          
  const files = reachableFromEntry()
  assert.ok(files.size >= 10,
    `the entry point reaches only ${files.size} files. The onboarding is `
    + 'built from more than that, so something has been unmounted.')
})

test('every screen file still in the tree is either reached or plainly unused', () => {
                                                                              
                                                                          
                                                                      
  const reached = reachableFromEntry()
  const onboard = readdirSync(join(SRC, 'onboard'))
    .filter((one) => one.endsWith('.tsx') || one.endsWith('.ts'))
  const missed = onboard.filter((one) =>
    !reached.has(join(SRC, 'onboard', one)))
  assert.ok(missed.length <= 2,
    `${missed.length} files in onboard/ are not reachable from the entry `
    + `point: ${missed.join(', ')}. That is how a working screen goes dark.`)
})

                                                                              
                                                    
  
                                                                               
                                   
  
                                                                         
                                                                             
                                                                             
                                                                            
                                                            
  
                                                                            
                                                                            
                                                                            
                                                                             
                    
                                                                               

test('the live card read is refreshed when a job finishes, not only when the card changes', () => {
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  const code = source
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .split('\n').map((line) => line.replace(/\/\/.*$/, '')).join('\n')

  const effect = code.match(/void askAhead\(what\)\s*\}, \[([^\]]*)\]/)
  assert.ok(effect, 'the effect that reads a card ahead of time has moved')
  assert.match(effect[1]!, /worldMoved/,
    'the live read depends only on the card id, so a card the operator returns '
    + 'to after a job shows what was true before the job ran')

                                                                           
                                              
  const bumps = code.match(/setWorldMoved\(/g) || []
  assert.ok(bumps.length >= 2,
    `setWorldMoved is called ${bumps.length} time(s); both dismiss paths -- the `
    + 'queued-completions one and the single-job one -- have to move it')
})

test('dismissing a finished job re-reads BOTH the card rows and the ladder', () => {
                                                                           
                                                                             
                                                                     

                                                                              
                                                                           
                                                                  
  const source = readFileSync(
    new URL('../src/onboard/Onboard.tsx', import.meta.url), 'utf8')
  const code = source
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .split('\n').map((line) => line.replace(/\/\/.*$/, '')).join('\n')

                                                                             
                                                                           
                                                                              
  let at = 0
  let paired = 0
  for (;;) {
    const found = code.indexOf('setWorldMoved(', at)
    if (found < 0) break
    if (/\breload\(\)/.test(code.slice(found, found + 240))) paired += 1
    at = found + 1
  }
  const bumped = (code.match(/setWorldMoved\(/g) || []).length
  assert.equal(paired, bumped,
    `${bumped - paired} of ${bumped} dismiss paths move the counter without `
    + 'reloading the ladder, so the rows and the button can disagree')
})
