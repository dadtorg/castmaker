                                                                                
                             
  
                                                       
  
                                                                              
                                                                              
                                                                             
                                                                              
                                                                               
                                                                        
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { accessSync, chmodSync, constants, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const boot = await import(new URL('../../scripts/lib/bootstrap.mjs', import.meta.url).href)
const toolchain = await import(new URL('../../scripts/lib/toolchain.mjs', import.meta.url).href)

test('skipped entirely on win32, before the check ever runs', () => {
  let called = false
  boot.repairWebToolchain({ root: '/nonexistent' }, {
    platform: 'win32',
    check: () => { called = true },
  })
  assert.equal(called, false, 'Windows binaries do not lose their executable bit; there is nothing to repair')
})

test('a Refusal from the check becomes a BootstrapError carrying the headline and every remedy line', () => {
  const refusal = new toolchain.Refusal('vite is not executable.', ['Put it back:', '    chmod +x path/to/.bin/*'])
  assert.throws(() => {
    boot.repairWebToolchain({ root: '/nonexistent' }, {
      platform: 'linux',
      check: () => { throw refusal },
    })
  }, (error: unknown) => {
    assert.ok(error instanceof boot.BootstrapError, 'main() only recognises this as its own kind of error')
    const message = (error as Error).message
    assert.ok(message.includes('vite is not executable.'))
    assert.ok(message.includes('chmod +x path/to/.bin/*'),
      'the remedy has to be IN the message: main() prints only error.message, never a Refusal\'s .remedy')
    return true
  })
})

test('anything other than a Refusal is not reinterpreted', () => {
  const original = new TypeError('unrelated failure')
  assert.throws(() => {
    boot.repairWebToolchain({ root: '/nonexistent' }, { platform: 'linux', check: () => { throw original } })
  }, (error: unknown) => error === original)
})

test('a real, unexecutable web/node_modules/.bin/vite is repaired against a real temporary tree', { skip: process.platform === 'win32' }, (t) => {
  const root = mkdtempSync(join(tmpdir(), 'castden-toolchain-test-'))
  t.after(() => rmSync(root, { recursive: true, force: true }))
  const bin = join(root, 'web', 'node_modules', '.bin')
  mkdirSync(bin, { recursive: true })
  const vite = join(bin, 'vite')
  writeFileSync(vite, '#!/bin/sh\necho vite\n')
  chmodSync(vite, 0o644)                                                 
  assert.throws(() => accessSync(vite, constants.X_OK), 'the fixture must start unrepaired, or this proves nothing')
  boot.repairWebToolchain({ root }, { platform: 'darwin' })                                     
  assert.doesNotThrow(() => accessSync(vite, constants.X_OK), 'the default check must actually repair it')
})
