                                                                                     
  
                                                   
  
                                                                            
                                                                            
                                                           
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, readdirSync, existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
// @ts-expect-error -- a plain .mjs script without type declarations
import { options, seedEntries, stageContext } from '../../scripts/publish-runpod-images.mjs'

const file = (extra: Record<string, unknown> = {}) => ({
  path: 'loras/example.safetensors', bytes: 10, sha256: 'a'.repeat(64),
  url: 'https://civitai.com/api/download/models/1?fileId=1', auth: 'civitai', ...extra,
})

test('a manifest with no seed entries yields an empty list', () => {
  assert.deepEqual(seedEntries({ files: [file()] }), [])
})

test('seed entries are still validated when present', () => {
  const seeded = file({ url: null, seed: 'example.safetensors' })
  assert.deepEqual(seedEntries({ files: [seeded] }), [{ seed: 'example.safetensors', bytes: 10, sha256: 'a'.repeat(64) }])
  assert.throws(() => seedEntries({ files: [file({ url: null, seed: '../escape' })] }))
})

test('--seed-dir is optional at parse time; --output-dir is not', () => {
  const parsed = options(['--version', '2026.09.27.1', '--output-dir', '/private/out'])
  assert.equal(parsed['seed-dir'], undefined)
  assert.throws(() => options(['--version', '2026.09.27.1']), /--output-dir/)
})

test('staging with no seeds still creates an empty seeds folder for the Dockerfile', () => {
  const destination = join(mkdtempSync(join(tmpdir(), 'castden-publish-test-')), 'context')
  const staged = stageContext(destination, null, [])
  assert.ok(existsSync(join(destination, 'seeds')))
  assert.deepEqual(readdirSync(join(destination, 'seeds')), [])
  assert.ok(staged.files.every((row: { path: string }) => !row.path.startsWith('seeds/')))
})
