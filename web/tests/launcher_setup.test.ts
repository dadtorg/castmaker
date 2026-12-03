                                                                                
                                                         
  
                                                   
  
                                                                           
                                                                              
                                                                             
                                                                          
                                                                       
   
import { test } from 'node:test'
import assert from 'node:assert/strict'

const setup = await import(new URL('../../scripts/setup.mjs', import.meta.url).href)
const boot = await import(new URL('../../scripts/lib/bootstrap.mjs', import.meta.url).href)

function capture() {
  const lines: string[] = []
  return { lines, log: (message: string) => { lines.push(message) } }
}

test('the Node floor is checked before the installer is ever loaded, and its arguments are forwarded past "runpod"', async () => {
  let checked = 0
  let loadedWith: string[] | null = null
  const result = await setup.run(['runpod', 'install', '--max-cost', '8'], {
    requireNode: () => { checked += 1 },
    managedSetup: async (args: string[]) => { loadedWith = args; return 0 },
  })
  assert.equal(checked, 1)
  assert.deepEqual(loadedWith, ['install', '--max-cost', '8'])
  assert.equal(result, 0)
})

test('a failing Node floor refuses before the installer is ever loaded, in main()\'s own wording', async () => {
  const out = capture()
  let loaded = false
  const result = await setup.run(['runpod'], {
    requireNode: () => { throw new boot.BootstrapError('Node.js 20 or newer is required. Install a current LTS release from https://nodejs.org/.') },
    managedSetup: async () => { loaded = true; return 0 },
    log: out.log,
  })
  assert.equal(loaded, false, 'the installer must never be reached once the Node gate refuses')
  assert.equal(result, 1)
  assert.ok(out.lines.some((line) => line.includes('Castmaker: Node.js 20 or newer is required')))
})

test('a BootstrapError from the installer is printed exactly as main() prints one, not swallowed', async () => {
  const out = capture()
  const result = await setup.run(['runpod', 'install'], {
    requireNode: () => {},
    managedSetup: async () => { throw new boot.BootstrapError('CASTDEN_BOOTSTRAP_HOME must point outside this checkout.') },
    log: out.log,
  })
  assert.equal(result, 1)
  assert.ok(out.lines.some((line) => line === '\nCastmaker: CASTDEN_BOOTSTRAP_HOME must point outside this checkout.\n'),
    'the real cause, not a fixed sentence that fits every failure')
})

test('anything else the installer throws is still printed, plus the way out -- never a silent guess', async () => {
  const out = capture()
  const result = await setup.run(['runpod', 'install'], {
    requireNode: () => {},
    managedSetup: async () => { throw new TypeError('spawn ENOENT') },
    log: out.log,
  })
  assert.equal(result, 1)
  const said = out.lines.join('\n')
  assert.ok(said.includes('spawn ENOENT'), 'the real, unanticipated error must still be visible')
  assert.ok(said.includes('npm run setup again'), 'and the way out has to be there beside it')
  assert.ok(said.includes('report'), 'a repeat failure has to be reportable, not just retryable')
})

test('a managedSetup that actually resolves with an exit code is not treated as a failure', async () => {
  const out = capture()
  const result = await setup.run(['runpod', 'install'], {
    requireNode: () => {},
    managedSetup: async () => 7,                                                                    
    log: out.log,
  })
  assert.equal(result, 7)
  assert.equal(out.lines.length, 0, 'a resolved exit code is not this wrapper\'s to narrate')
})

test('anything other than "runpod" as the first argument goes to the ordinary local setup, untouched', async () => {
  let calledWith: [string, string[]] | null = null
  const result = await setup.run(['--check'], {
    requireNode: () => { throw new Error('must not be consulted for the ordinary path; main() checks its own floor') },
    managedSetup: async () => { throw new Error('must never be loaded for the ordinary path') },
    main: async (mode: string, args: string[]) => { calledWith = [mode, args]; return 0 },
  })
  assert.deepEqual(calledWith, ['setup', ['--check']])
  assert.equal(result, 0)
})
