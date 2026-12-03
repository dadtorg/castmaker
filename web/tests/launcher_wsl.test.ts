                                                                          
                                                                
  
                                                 
  
                                                                          
                                                                               
                                                                             
                                                                           
                                                                             
                                          
   
import { test } from 'node:test'
import assert from 'node:assert/strict'

const boot = await import(new URL('../../scripts/lib/bootstrap.mjs', import.meta.url).href)

type Call = { command: string, args: string[] }

function alwaysFails() {
  const calls: Call[] = []
  return { calls, run: async (command: string, args: string[]) => { calls.push({ command, args }); return { code: 1, output: '' } } }
}

test('WSL is tried in order -- wslview, then cmd.exe, then xdg-open -- and stops at the first success', async () => {
  const f = alwaysFails()
  const result = await boot.openBrowser('http://127.0.0.1:8421', {
    platform: 'linux',
    readProcVersion: () => 'Linux version 5.15.90-microsoft-standard-WSL2',
    run: f.run,
  })
  assert.equal(result, false, 'every attempt failed, so the caller must print the address itself')
  assert.equal(f.calls.length, 3)
  assert.equal(f.calls[0]?.command, 'wslview')
  assert.deepEqual(f.calls[0]?.args, ['http://127.0.0.1:8421'])
  assert.equal(f.calls[1]?.command, 'cmd.exe')
  assert.deepEqual(f.calls[1]?.args, ['/c', 'start', '', 'http://127.0.0.1:8421'])
  assert.equal(f.calls[2]?.command, 'xdg-open')
  assert.deepEqual(f.calls[2]?.args, ['http://127.0.0.1:8421'])
})

test('WSL stops at wslview when it succeeds, and never tries cmd.exe or xdg-open', async () => {
  const calls: Call[] = []
  const run = async (command: string, args: string[]) => { calls.push({ command, args }); return { code: command === 'wslview' ? 0 : 1, output: '' } }
  const result = await boot.openBrowser('http://127.0.0.1:8421', {
    platform: 'linux', readProcVersion: () => 'Linux version 5.15.90-microsoft-standard-WSL2', run,
  })
  assert.equal(result, true)
  assert.equal(calls.length, 1)
})

test('WSL detection is case-insensitive and does not require the standard suffix', async () => {
  const f = alwaysFails()
  await boot.openBrowser('http://x', { platform: 'linux', readProcVersion: () => 'Linux version 4.4.0-MICROSOFT', run: f.run })
  assert.equal(f.calls[0]?.command, 'wslview')
})

test('ordinary Linux -- no /proc/version, or one that says nothing about Microsoft -- is unchanged', async () => {
  for (const readProcVersion of [
    () => 'Linux version 6.8.0-generic (buildd@lcy02)',
    () => { throw new Error('ENOENT') },
  ]) {
    const f = alwaysFails()
    const result = await boot.openBrowser('http://127.0.0.1:8421', { platform: 'linux', readProcVersion, run: f.run })
    assert.equal(result, false)
    assert.equal(f.calls.length, 1, 'a plain Linux box gets exactly the one attempt it always got')
    assert.equal(f.calls[0]?.command, 'xdg-open')
  }
})

test('darwin and win32 never consult /proc/version at all', async () => {
  for (const platform of ['darwin', 'win32']) {
    const f = alwaysFails()
    let readProcVersionCalled = false
    await boot.openBrowser('http://127.0.0.1:8421', {
      platform, run: f.run, readProcVersion: () => { readProcVersionCalled = true; return 'microsoft' },
    })
    assert.equal(readProcVersionCalled, false, `${platform} must not probe for WSL at all`)
    assert.equal(f.calls.length, 1)
    assert.equal(f.calls[0]?.command.includes('sh'), false)
  }
})
