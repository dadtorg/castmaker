                                                                                          
  
                                                
  
                                                                            
                                                                             
                                                                            
                                                
  
                                                                              
                                                                           
                                                                   
                                                                               
                                  
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { accessSync, chmodSync, constants, mkdirSync, mkdtempSync, readFileSync,
  rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const { webDependencies, Refusal, repaired } =
  await import('../../scripts/lib/toolchain.mjs')

                                                                        
                                                              
function healthy(): string {
  const root = mkdtempSync(join(tmpdir(), 'castden-conformance-'))
  const web = join(root, 'web')
  mkdirSync(join(web, 'node_modules', '.bin'), { recursive: true })
  mkdirSync(join(web, 'node_modules', '@esbuild',
    `${process.platform}-${process.arch}`), { recursive: true })
  for (const name of ['vite', 'tsc']) {
    const one = join(web, 'node_modules', '.bin', name)
    writeFileSync(one, '#!/bin/sh\nexit 0\n')
    chmodSync(one, 0o755)
  }
  return web
}

                                                                             
                                                                            
                                                                
const NAMES_A_THING = [
  /\b(npm|node|python3?|pip|git|chmod|rm|export)\b/,
  /[/\\][\w.\-]+/,
  /https?:\/\/\S+/,
]

function namesARemedy(said: string): boolean {
  if (said.trim() === '') return false
  for (const empty of ['something went wrong', 'an error occurred', 'try again']) {
    if (said.toLowerCase().trim().replace(/\.$/, '') === empty) return false
  }
  return NAMES_A_THING.some((one) => one.test(said))
}

                                                                             
                                                                       
function refusalFrom(web: string, why: string,
                    options: { mend?: boolean } = {}): InstanceType<typeof Refusal> {
  try {
    webDependencies(web, options)
  } catch (error) {
    assert.ok(error instanceof Refusal,
      `${why}: threw ${String(error)} instead of refusing -- a raw throw here `
      + 'reaches the operator as a Node stack trace with no remedy attached')
    return error as InstanceType<typeof Refusal>
  }
  assert.fail(`${why}: was accepted as healthy, so the failure it causes `
    + 'arrives later, from somewhere else, with nothing pointing back here')
}

function assertActionable(web: string, why: string): void {
  const refusal = refusalFrom(web, why)
  const said = [refusal.message, ...(refusal.remedy ?? [])].join('\n')
  assert.ok(refusal.message.trim() !== '', `${why}: refused with no headline`)
  assert.ok(namesARemedy(said),
    `${why}: said ${JSON.stringify(said)}, which names no command, no path and `
    + 'no address -- there is nothing an operator can do with it')
}

test('a healthy tree is accepted', () => {
  const web = healthy()
  try {
    webDependencies(web)
  } finally {
    rmSync(join(web, '..'), { recursive: true, force: true })
  }
})

test('no node_modules at all is named, with the command that makes it', () => {
  const web = healthy()
  rmSync(join(web, 'node_modules'), { recursive: true, force: true })
  assertActionable(web, 'a tree with no toolchain')
  const refusal = refusalFrom(web, 'a tree with no toolchain')
  assert.ok([refusal.message, ...(refusal.remedy ?? [])].join('\n')
    .includes('npm run setup'), 'the remedy is a command in this project')
  rmSync(join(web, '..'), { recursive: true, force: true })
})

test('a toolchain built for another computer is named as that', () => {
                                                                       
                                                                            
                                                                     
                                                                      
  const web = healthy()
  rmSync(join(web, 'node_modules', '@esbuild'), { recursive: true, force: true })
  mkdirSync(join(web, 'node_modules', '@esbuild', 'win32-x64'), { recursive: true })
  assertActionable(web, 'a Windows toolchain on this machine')
  const said = [refusalFrom(web, 'x').message,
                ...(refusalFrom(web, 'x').remedy ?? [])].join('\n')
  assert.ok(said.includes('win32-x64'),
    'the refusal has to name what it actually found, or it is a guess')
  assert.ok(said.includes(`${process.platform}-${process.arch}`),
    'and what it expected, or there is nothing to compare')
  rmSync(join(web, '..'), { recursive: true, force: true })
})

test('a toolchain that is present but not runnable is REPAIRED', () => {
                                                                              
                                                                            
                                                                         
                                               

                                                                          
                                                                         
                                                                             
                                             
  const web = healthy()
  const vite = join(web, 'node_modules', '.bin', 'vite')
  chmodSync(vite, 0o644)
  const before = repaired.length

  webDependencies(web)                                          

  accessSync(vite, constants.X_OK)                                        
  assert.ok(repaired.length > before,
    'a repair nobody is told about is indistinguishable from a bug that went '
    + 'away on its own')
  assert.ok(repaired.at(-1)?.includes('executable bit'),
    'and it has to say what was actually done, not that "something" was fixed')
  rmSync(join(web, '..'), { recursive: true, force: true })
})

test('a bit it could not restore falls back to naming the command', () => {
                                                                             
                                                                        
                                                     
  const web = healthy()
  chmodSync(join(web, 'node_modules', '.bin', 'vite'), 0o644)
  const refusal = refusalFrom(
    web, 'an unrunnable toolchain with mending switched off',
    { mend: false })
  const said = [refusal.message, ...(refusal.remedy ?? [])].join('\n')
  assert.ok(said.includes('chmod +x'), 'the fallback remedy is one command')
  assert.ok(namesARemedy(said))
  rmSync(join(web, '..'), { recursive: true, force: true })
})

test('an empty scope directory is not read as a wrong platform', () => {
                                                                          
                                                                            
                                                                             
  const web = healthy()
  rmSync(join(web, 'node_modules', '@esbuild'), { recursive: true, force: true })
  mkdirSync(join(web, 'node_modules', '@esbuild'), { recursive: true })
  webDependencies(web)                           
  rmSync(join(web, '..'), { recursive: true, force: true })
})

test('a scope holding this machine AND another is accepted', () => {
                                                                          
                                                                                  
  const web = healthy()
  mkdirSync(join(web, 'node_modules', '@esbuild', 'win32-x64'), { recursive: true })
  webDependencies(web)                           
  rmSync(join(web, '..'), { recursive: true, force: true })
})

test('two conditions at once still produce one actionable refusal', () => {
                                                                           
                                                                        
                                   
  const web = healthy()
  rmSync(join(web, 'node_modules', '@esbuild'), { recursive: true, force: true })
  mkdirSync(join(web, 'node_modules', '@esbuild', 'win32-x64'), { recursive: true })
  chmodSync(join(web, 'node_modules', '.bin', 'vite'), 0o644)
  assertActionable(web, 'a wrong-platform AND unrunnable toolchain')
  rmSync(join(web, '..'), { recursive: true, force: true })
})

const TOOLCHAIN_SOURCE = readFileSync(
  new URL('../../scripts/lib/toolchain.mjs', import.meta.url), 'utf8')

test('every refusal this module can raise carries a remedy', () => {
                                                                             
                                                                        
                                                    
  const raised = TOOLCHAIN_SOURCE.match(/new Refusal\(/g) ?? []
  assert.ok(raised.length >= 4, 'this test must follow the refusals')
                                                                         
                                                                        
                                                                          
           
  for (const piece of TOOLCHAIN_SOURCE.split('new Refusal(').slice(1)) {
    const head = piece.slice(0, 900)
    assert.ok(head.includes('['),
      `a Refusal was raised with no remedy lines: ${head.slice(0, 120)}`)
  }
})
