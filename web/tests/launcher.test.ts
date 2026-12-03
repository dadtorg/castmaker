                                                                              
  
                                             
  
                                                                            
                                                                             
                                                                              
                                                           
  
                                                                               
                                                                            
                                                                              
                                                                            
                     
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { homedir } from 'node:os'

const processes = readFileSync(
  new URL('../../scripts/lib/processes.mjs', import.meta.url), 'utf8')
const ports = readFileSync(
  new URL('../../scripts/lib/ports.mjs', import.meta.url), 'utf8')
const dev = readFileSync(
  new URL('../../scripts/dev.mjs', import.meta.url), 'utf8')
                                             
  
                                                                             
                                                                               
                                                              
function codeOf(relative: string): string {
  return readFileSync(new URL(relative, import.meta.url), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .split('\n').map((line) => line.replace(/\/\/.*$/, '')).join('\n')
}

const toolchain = readFileSync(
  new URL('../../scripts/lib/toolchain.mjs', import.meta.url), 'utf8')

test('a closed window stops the servers it started', () => {
  const handlers = /for \(const signal of \[([^\]]*)\]\)/.exec(processes)
  assert.ok(handlers !== null, 'the signal list moved; this test must follow it')
                                                                            
                                                                             
                                                                          
  const listed = handlers[1] ?? ''
  assert.ok(listed !== '', 'the signal list is empty; this test must follow it')
  for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) {
    assert.ok(listed.includes(signal),
      `${signal} must be handled or the server outlives its launcher`)
  }
})

test('only this launcher, only this tree, only with no living parent', () => {
                                                                           
                                                                             
                                                           
  const body = /export function orphan[\s\S]*?\n\}/.exec(ports)
  assert.ok(body !== null, 'orphan() moved; this test must follow it')
  assert.ok(body[0].includes("Number(parent) !== 1"),
    'its launcher must be gone')
  assert.ok(body[0].includes("from server import serve"),
    'it must be one of ours')
                                                                          
                                                                               
                                                                             
                                                                               
  assert.ok(body[0].includes('-d') || body[0].includes("'cwd'"),
    "it must be THIS tree's")
  assert.ok(/return null\n\s*\}\n\}/.test(body[0]) || body[0].includes('catch'),
    'unreadable is not orphaned')
})

test('nothing is reclaimed on a platform where the check is partial', () => {
  const body = /export function orphan[\s\S]*?\n\}/.exec(ports)
  assert.ok(body !== null)
  assert.ok(body[0].includes("process.platform === 'win32'"),
    'a half-checked version of this would end somebody else’s server')
})

test('a port held by anything else is still moved around, never taken', () => {
                                                                              
                                                                              
                        
  assert.ok(ports.includes('MOVE, DO NOT RECLAIM'))
  assert.ok(!/process\.kill/.test(ports),
    'ports.mjs names the litter; the launcher decides what to do about it')
})

test('a full range names what is holding it and stops nothing', () => {
                                                                              
                                                                             
                                                                            
  assert.ok(dev.includes('holding the first few'))
  assert.ok(/holders\.push\(/.test(dev))
  assert.ok(dev.includes('Nothing was stopped'))
  assert.ok(dev.includes('npm run dev -- --port'),
    'a full range must offer the way out that needs nobody stopped')
})

test('THE LAUNCHER SIGNALS NOTHING IT DID NOT START', () => {
                                                                            
                                                                          
                                                                               
                                                        

                                                                          
                                                                            
                                                                   
  const code = codeOf('../../scripts/dev.mjs')
  assert.ok(!/process\.kill/.test(code),
    'dev.mjs can send a signal')
  assert.ok(!/\borphan\b/.test(code),
    'dev.mjs still reaches for the reclaim')
  assert.ok(code.includes('SEARCH_SPAN'),
    'searching wider is what replaced stopping things')
})

test('a port can be named, and a nonsense one is refused', () => {
                                                                            
                                                                            
  assert.ok(dev.includes("asked('--port', 'CASTDEN_PORT'"))
  assert.ok(dev.includes("asked('--api', 'CASTDEN_API_PORT'"))
  assert.ok(/is not a port/.test(dev),
    'a number that is not a number must refuse rather than fall back, or two '
    + 'checkouts quietly share a server again')
})

test('a file change does not kill a machine setup in flight', () => {
                                                                         
                                                                             
                                                                           
                                                                              
                                                                            
                                                                             
                                                              
  assert.ok(dev.includes('reload=False'),
    'a reload takes the running install with it')
  assert.ok(!dev.includes('reload=True'))
})

test('a child that dies says what it said on the way out', () => {
                                                                           
                                                                               
                                                                            
                                                                           
  assert.ok(processes.includes('LAST_LINES'),
    'the last of a child\'s output has to be kept to be repeated')
  assert.ok(/The last of what it said/.test(processes),
    'the cause must be printed beside the announcement that it stopped')
  assert.ok(/printed nothing at all before it stopped/.test(processes),
    'a child that said nothing must say so, or the absence reads as a bug here')
})

test('a broken pipe does not take the launcher down with it', () => {
                                                                             
                                                                             
                                                                          
                            
  assert.ok(/stream\.on\('error'/.test(processes),
    'both child streams need an error handler or the launcher crashes raw')
})

test('the launcher reports its own crash rather than throwing one', () => {
  assert.ok(dev.includes('uncaughtException') && dev.includes('unhandledRejection'),
    'the try/catch below catches Refusal only, and reaches no async callback')
  assert.ok(dev.includes('CASTDEN_TRACE=1'),
    'a crash has to name the switch that would have recorded it')
})

test('orphan() still exists and still nobody calls it to kill', () => {
                                                                             
                                                                          
                                                                            
                                                                       
                
  const body = /export function orphan[\s\S]*?\n\}/.exec(ports)
  assert.ok(body !== null, 'orphan() moved; this test must follow it')
  assert.ok(!codeOf('../../scripts/dev.mjs').includes('orphan'),
    'the launcher calls orphan again, which is how it came to stop things')
})

test('a toolchain built for another computer is named, not loaded', () => {
                                                                             
                                                                            
                                                                              
                                                                          
                                                                             
                                                               
  assert.ok(toolchain.includes('nativeBinariesMatchThisMachine'),
    'the mismatch has to be found before the process that would crash on it')
  assert.ok(toolchain.includes('${process.platform}-${process.arch}'),
    'the check is against THIS machine, not a hardcoded triple')
  assert.ok(/@esbuild[\s\S]{0,40}@rollup/.test(toolchain),
    'both of vite\'s native dependencies ship this way')
})

test('a toolchain that is present but not runnable is named too', () => {
                                                                             
                                                                              
                                                                            
                                                                           
                                                                      
  assert.ok(toolchain.includes('constants.X_OK'),
    'present is not the same as runnable')
  assert.ok(toolchain.includes('chmod +x'),
    'and the remedy is one command, not a description of the problem')
})

test('the launcher scrubs what it writes, by shape and by name', async () => {
                                                                             
                                                                         
                                                                         
                                                                              
                                              

                                                                              
                                                                             
                                                                         
                                                                             
                                                                      
                                                               
  const { scrub } = await import('../../scripts/lib/trace.mjs')
  const home = homedir()

  assert.equal(scrub(`${home}/castden-test/keys/runpod`), '~/castden-test/keys/runpod',
    'a path in a file posted for help names the person who posted it')
  assert.equal(scrub('refused rpa_ABCDEFGHIJKLMNOPQRSTUV'), 'refused rpa_<redacted>')
  assert.equal(scrub('Authorization: Bearer sk-live-abcdef'),
    'Authorization: Bearer <redacted>')
  assert.equal(scrub('https://civitai.com/api/x?token=deadbeef01'),
    'https://civitai.com/api/x?token=<redacted>')
  assert.equal(scrub('using hf_AAAAAAAAAAAAAAAA'), 'using hf_<redacted>')
  assert.ok(!scrub('id 241f998d005c3674ec256611963554c4').includes('241f998d'),
    'a long hex run is a token far more often than it is anything else')

                                                                            
                                                                              
                    
  const plain = 'INFO:     Uvicorn running on http://127.0.0.1:8421'
  assert.equal(scrub(plain), plain)
  assert.equal(scrub(''), '')
})

test('a terminal that went away does not end a run in flight', () => {
                                                                              
                      

                                                            
                                                                

                                                                             
                                                                               
                                                                               
                                                                              

                                                                          
                                                                         
                                                                           
                    
  assert.ok(dev.includes('function outputIsGone'),
    'a write failure has to be told apart from a real crash')
  assert.ok(/EPIPE|EIO/.test(dev), 'by the codes that actually mean it')
  assert.ok(/if \(outputIsGone\(error\)\) \{[\s\S]{0,220}?return/.test(dev),
    'and it must RETURN rather than exit -- the work is on a thread in the '
    + 'server and does not need anybody looking at it')
  assert.ok(dev.includes('if (!deaf) process.stderr.write'),
    'and nothing may try to print after printing is what failed')
})
