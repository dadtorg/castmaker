                                                                                      
  
                                                   
  
                                                                                
                                                                                
                                                                             
                                                                               
                                                                               
                                                                         
                                                                            
                                      
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdirSync, mkdtempSync, readdirSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const boot = await import(new URL('../../scripts/lib/bootstrap.mjs', import.meta.url).href)

function fixture() {
  const state = mkdtempSync(join(tmpdir(), 'castden-venvs-test-'))
  const logged: string[] = []
  const ctx = {
    state,
    service: join(state, 'service.json'),
    log: (message: string) => { logged.push(message) },
  }
  const venvsDir = join(state, 'venvs')
  mkdirSync(venvsDir, { recursive: true })
  const makeVenv = (name: string) => {
    const bin = process.platform === 'win32' ? join(venvsDir, name, 'Scripts') : join(venvsDir, name, 'bin')
    mkdirSync(bin, { recursive: true })
    const python = join(bin, process.platform === 'win32' ? 'python.exe' : 'python')
    writeFileSync(python, '')
    return python
  }
  return {
    ctx, logged, venvsDir, makeVenv,
    cleanup: () => rmSync(state, { recursive: true, force: true }),
  }
}

function remaining(venvsDir: string): string[] {
  return readdirSync(venvsDir).sort()
}

test('keeps only the just-installed venv when no service is recorded', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const kept = f.makeVenv('aaaa-1111')
  f.makeVenv('bbbb-2222')
  f.makeVenv('cccc-3333')
  await boot.pruneVenvs(f.ctx, { python: kept })
  assert.deepEqual(remaining(f.venvsDir), ['aaaa-1111'])
  assert.ok(f.logged.some((line) => line === 'Removed 2 unused Python environments.'))
})

test('protects a live service\'s venv, and only while it actually answers', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const kept = f.makeVenv('aaaa-1111')
  const servicePython = f.makeVenv('bbbb-2222')
  f.makeVenv('cccc-3333')
  writeFileSync(f.ctx.service, JSON.stringify({ port: 18099, instanceId: 'live-one', python: servicePython }))
  await boot.pruneVenvs(f.ctx, { python: kept }, { probe: async (_url: string, id: string) => id === 'live-one' })
  assert.deepEqual(remaining(f.venvsDir), ['aaaa-1111', 'bbbb-2222'])
})

test('a dead service does not protect its venv', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const kept = f.makeVenv('aaaa-1111')
  const servicePython = f.makeVenv('bbbb-2222')
  writeFileSync(f.ctx.service, JSON.stringify({ port: 18099, instanceId: 'stale', python: servicePython }))
  await boot.pruneVenvs(f.ctx, { python: kept }, { probe: async () => false })
  assert.deepEqual(remaining(f.venvsDir), ['aaaa-1111'])
})

test('never removed: a symlink, however it is named, and whatever it points at', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const kept = f.makeVenv('aaaa-1111')
  const targetDir = mkdtempSync(join(tmpdir(), 'castden-venvs-link-target-'))
  t.after(() => rmSync(targetDir, { recursive: true, force: true }))
  const linkName = process.platform === 'win32' ? 'junction-to-outside' : 'zzzz-outside'
  symlinkSync(targetDir, join(f.venvsDir, linkName), process.platform === 'win32' ? 'junction' : 'dir')
  await boot.pruneVenvs(f.ctx, { python: kept })
  assert.ok(remaining(f.venvsDir).includes(linkName), 'a symlink must never be removed as if it were a real venv')
  assert.equal(f.logged.some((line) => line.includes('Removed')), false,
    'the only entry besides the kept one is a symlink, so nothing real was removed')
})

test('nothing is removed, and nothing is logged, when only the kept venv exists', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const kept = f.makeVenv('aaaa-1111')
  await boot.pruneVenvs(f.ctx, { python: kept })
  assert.deepEqual(remaining(f.venvsDir), ['aaaa-1111'])
  assert.equal(f.logged.length, 0, 'a run that removed nothing must say nothing')
})

test('a removal failure is tolerated: logged, and does not stop the rest from being tried', { skip: process.platform === 'win32' }, async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const kept = f.makeVenv('aaaa-1111')
  f.makeVenv('bbbb-2222')
  f.makeVenv('cccc-3333')
  const { chmodSync } = await import('node:fs')
                                                                                
                                                                             
                                                                        
                                                                       
                                                           
  chmodSync(f.venvsDir, 0o500)
  try {
    await boot.pruneVenvs(f.ctx, { python: kept })
  } finally {
    chmodSync(f.venvsDir, 0o700)
  }
  assert.deepEqual(remaining(f.venvsDir), ['aaaa-1111', 'bbbb-2222', 'cccc-3333'],
    'a removal that could not complete must leave its candidate in place, not half-deleted or gone')
  const failures = f.logged.filter((line) => line.includes('Could not remove'))
  assert.equal(failures.length, 2, 'both orphaned venvs must be tried, and each failure logged -- neither skipped nor fatal')
  assert.equal(f.logged.some((line) => line.startsWith('Removed')), false, 'nothing was actually removed')
})

test('missing venvs/ or an unreadable installed.python is a quiet no-op', async (t) => {
  const state = mkdtempSync(join(tmpdir(), 'castden-venvs-noop-'))
  t.after(() => rmSync(state, { recursive: true, force: true }))
  const logged: string[] = []
  const ctx = { state, service: join(state, 'service.json'), log: (m: string) => logged.push(m) }
  await boot.pruneVenvs(ctx, { python: '' })
  assert.equal(logged.length, 0)
})
