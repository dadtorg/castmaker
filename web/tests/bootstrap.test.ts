import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync, rmSync, existsSync, symlinkSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { createServer } from 'node:net'
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { gzipSync, deflateRawSync } from 'node:zlib'

const boot = await import(new URL('../../scripts/lib/bootstrap.mjs', import.meta.url).href)
const managed = await import(new URL('../../scripts/lib/managed-uv.mjs', import.meta.url).href)

type Call = { command: string, args: string[], cwd?: string, env?: Record<string, string> }
function fixture() {
  const temporary = mkdtempSync(join(tmpdir(), 'castden-bootstrap-test-'))
  const root = join(temporary, 'checkout with spaces')
  mkdirSync(join(root, 'web', 'src'), { recursive: true })
  writeFileSync(join(root, 'pyproject.toml'), '[project]\nname="fixture"\nversion="0.1"\ndependencies=[]\n')
  writeFileSync(join(root, 'requirements.lock'), '# Runtime dependencies\n')
  writeFileSync(join(root, '.env.example'), 'COMFY_URL=\n')
  writeFileSync(join(root, 'web', 'package.json'), '{}')
  writeFileSync(join(root, 'web', 'package-lock.json'), '{}')
  writeFileSync(join(root, 'web', 'src', 'main.ts'), 'export const value = 1')
  const calls: Call[] = []
  let brokenWeb = false
  let brokenPython = false
  let fail = ''
  const run = async (command: string, args: string[], options: { cwd?: string, env?: Record<string, string> } = {}) => {
    calls.push({ command, args, cwd: options.cwd, env: options.env })
    if (args.includes('install') && fail === 'python') return { code: 2, output: 'package download failed' }
    if (args.includes('ci')) {
      if (fail === 'web') return { code: 3, output: 'network interrupted' }
      brokenWeb = false
    }
    if (args.includes('venv')) brokenPython = false
    if (args.includes('ls') && brokenWeb) return { code: 1, output: 'missing dependency' }
    if (args.some((arg) => arg.includes('packages_distributions')) && brokenPython) return { code: 1, output: 'incompatible package' }
    if (args.includes('build')) {
      if (fail === 'build') return { code: 4, output: 'build failed' }
      mkdirSync(join(root, 'web', 'dist', 'assets'), { recursive: true })
      writeFileSync(join(root, 'web', 'dist', 'index.html'), '<script src="/assets/main.js"></script>')
      writeFileSync(join(root, 'web', 'dist', 'assets', 'main.js'), 'const ok = 1')
    }
    return { code: 0, output: '' }
  }
                                                                            
                                                                              
                                                                               
                                                                              
  const ctx = boot.context({ root, env: { CASTDEN_BOOTSTRAP_HOME: join(temporary, 'runtime') }, run, log: () => {}, checkWebToolchain: () => {} })
  return {
    temporary, root, ctx, calls,
    setFailure: (value: string) => { fail = value },
    damageWeb: () => { brokenWeb = true },
    damagePython: () => { brokenPython = true },
    cleanup: () => rmSync(temporary, { recursive: true, force: true }),
  }
}

test('cold setup isolates Python and completes a production build without editing existing settings', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  writeFileSync(join(f.root, '.env'), 'COMFY_URL=http://renderer.invalid\n')
  const installed = await boot.prepare(f.ctx)
  assert.ok(installed.python.startsWith(f.ctx.state))
  const pip = f.calls.find((call) => call.args.includes('install'))
  assert.equal(pip?.command, installed.python)
  assert.ok(pip?.args.includes('--require-hashes'))
  assert.ok(pip?.args.includes('--only-binary=:all:'))
  assert.ok(pip?.args.includes('https://pypi.org/simple'))
  const project = f.calls.find((call) => call.args.includes('-e'))
  assert.ok(project?.args.includes('--no-deps'))
  assert.ok(f.calls.indexOf(pip!) < f.calls.indexOf(project!))
  assert.ok(f.calls.some((call) => call.args.includes('ci') && call.cwd === join(f.ctx.root, 'web')))
  assert.ok(installed.buildDigest)
  assert.equal(readFileSync(join(f.root, '.env'), 'utf8'), 'COMFY_URL=http://renderer.invalid\n')
  assert.equal(existsSync(join(f.ctx.state, 'setup.lock')), false)
})

test('rerun verifies dependencies and skips downloads only while fingerprints and artifacts match', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const first = await boot.prepare(f.ctx)
  f.calls.length = 0
  assert.equal((await boot.prepare(f.ctx)).python, first.python)
  assert.equal(f.calls.some((call) => call.args.includes('install') || call.args.includes('ci') || call.args.includes('build')), false)
  assert.ok(f.calls.some((call) => call.args.includes('check')))
  rmSync(join(f.root, 'web', 'dist', 'assets', 'main.js'))
  f.calls.length = 0
  await boot.prepare(f.ctx)
  assert.ok(f.calls.some((call) => call.args.includes('build')))
  assert.equal(f.calls.some((call) => call.args.includes('ci')), false)
})

test('partial installation resumes after failure and reports failure rather than readiness', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  f.setFailure('web')
  await assert.rejects(boot.prepare(f.ctx), /Installing browser dependencies did not finish/)
  const saved = JSON.parse(readFileSync(f.ctx.manifest, 'utf8'))
  assert.ok(saved.python)
  assert.equal(saved.buildFingerprint, undefined)
  assert.equal(existsSync(join(f.ctx.state, 'setup.lock')), false)
  f.setFailure(''); f.calls.length = 0
  const resumed = await boot.prepare(f.ctx)
  assert.equal(resumed.python, saved.python)
  assert.equal(f.calls.some((call) => call.args.includes('install')), false)
  assert.ok(f.calls.some((call) => call.args.includes('ci')))
})

test('stale or damaged dependencies repair themselves even when their folders still exist', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const first = await boot.prepare(f.ctx)
  f.damageWeb(); f.damagePython(); f.calls.length = 0
  const repaired = await boot.prepare(f.ctx)
  assert.notEqual(repaired.python, first.python)
  assert.ok(f.calls.some((call) => call.args.includes('ci')))
  writeFileSync(join(f.root, 'pyproject.toml'), '[project]\nname="fixture"\nversion="0.2"\ndependencies=[]\n')
  const updated = await boot.prepare(f.ctx)
  assert.notEqual(updated.python, repaired.python)
  writeFileSync(join(f.root, 'requirements.lock'), '# Updated runtime lock\n')
  assert.notEqual((await boot.prepare(f.ctx)).python, updated.python)
})

test('check never installs or creates a setup directory', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  await assert.rejects(boot.prepare(f.ctx, { check: true }), /npm run setup/)
  assert.equal(existsSync(f.ctx.state), false)
  assert.equal(f.calls.length, 0)
  await boot.prepare(f.ctx)
  f.calls.length = 0
  await boot.prepare(f.ctx, { check: true })
  assert.equal(f.calls.some((call) => call.args.includes('install') || call.args.includes('ci') || call.args.includes('build')), false)
})

test('source updates rebuild, and a failed rebuild never replaces the valid checkpoint', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const first = await boot.prepare(f.ctx)
  writeFileSync(join(f.root, 'web', 'src', 'main.ts'), 'export const value = 2')
  f.setFailure('build')
  await assert.rejects(boot.prepare(f.ctx), /Building the browser application did not finish/)
  assert.equal(JSON.parse(readFileSync(f.ctx.manifest, 'utf8')).buildFingerprint, first.buildFingerprint)
  f.setFailure('')
  assert.notEqual((await boot.prepare(f.ctx)).buildFingerprint, first.buildFingerprint)
})

test('Python installation failure does not publish a healthy environment', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  f.setFailure('python')
  await assert.rejects(boot.prepare(f.ctx), /Installing locked Python dependencies did not finish/)
  assert.equal(existsSync(f.ctx.manifest), false)
})

test('managed storage rejects checkout paths and symlinks into the checkout', (t) => {
  const f = fixture(); t.after(f.cleanup)
  assert.throws(() => boot.context({ root: f.root, env: { CASTDEN_BOOTSTRAP_HOME: join(f.root, 'runtime') } }), /outside/)
  const link = join(f.temporary, 'linked-runtime')
  symlinkSync(f.root, link, process.platform === 'win32' ? 'junction' : 'dir')
  assert.throws(() => boot.context({ root: f.root, env: { CASTDEN_BOOTSTRAP_HOME: link } }), /outside/)
})

test('existing setup lock prevents overlapping dependency writes', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  mkdirSync(f.ctx.state, { recursive: true })
  writeFileSync(join(f.ctx.state, 'setup.lock'), JSON.stringify({ pid: process.pid, id: 'other' }))
  await assert.rejects(boot.prepare(f.ctx), /already running/)
  assert.equal(f.calls.length, 0)
})

test('health requires Castmaker, readiness, and the exact launched instance', async () => {
  const answer = (value: unknown) => async () => new Response(JSON.stringify(value))
  assert.equal(await boot.healthAt('http://127.0.0.1:1', 'expected', answer({ product: 'other', ready: true, instance_id: 'expected' })), false)
  assert.equal(await boot.healthAt('http://127.0.0.1:1', 'expected', answer({ product: 'castden', ready: true, instance_id: 'old' })), false)
  assert.equal(await boot.healthAt('http://127.0.0.1:1', 'expected', answer({ product: 'castden', ready: true, instance_id: 'expected' })), true)
})

test('subprocess failure and timeout remain nonzero', async () => {
  assert.equal((await boot.runCommand(process.execPath, ['-e', 'process.exit(9)'], { quiet: true })).code, 9)
  assert.equal((await boot.runCommand(process.execPath, ['-e', 'setInterval(()=>{},1000)'], { quiet: true, timeout: 30 })).code, 124)
})

test('launcher skips an occupied port and opens only its verified synthetic service', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const installed = await boot.prepare(f.ctx)
  const occupied = createServer()
  await new Promise<void>((accept) => occupied.listen(0, '127.0.0.1', accept))
  t.after(() => occupied.close())
  const address = occupied.address()
  assert.ok(address && typeof address === 'object')
  let actualPort = 0
  let opened = ''
  const spawnServer = (_python: string, args: string[], options: { env: NodeJS.ProcessEnv, cwd: string }) => {
    actualPort = Number(/port=(\d+)/.exec(args[1] ?? '')?.[1])
    return spawn(process.execPath, ['-e', `
      const http = require('http');
      const server = http.createServer((req, res) => {
        res.setHeader('content-type','application/json');
        res.end(JSON.stringify({product:'castden',ready:true,instance_id:process.env.CASTDEN_INSTANCE_ID}));
        setTimeout(()=>server.close(()=>process.exit(7)),100);
      });
      server.listen(${actualPort}, '127.0.0.1');
    `], { ...options, stdio: 'ignore' })
  }
  const result = await boot.launch(f.ctx, installed, { open: true, port: address.port }, {
    spawnServer, open: async (url: string) => { opened = url; return true },
  })
  assert.notEqual(actualPort, address.port)
  assert.equal(opened, `http://127.0.0.1:${actualPort}`)
  assert.equal(result, 7)
  assert.equal(existsSync(f.ctx.service), false)
  assert.equal(existsSync(join(f.ctx.state, 'launch.lock')), false)
})

test('browser launch is shell-free on all platforms and has a failure fallback', async () => {
  for (const platform of ['darwin', 'win32', 'linux']) {
    const calls: Call[] = []
    const result = await boot.openBrowser('http://127.0.0.1:8421', {
      platform, run: async (command: string, args: string[]) => { calls.push({ command, args }); return { code: 1, output: '' } },
    })
    assert.equal(result, false)
    assert.ok(calls[0]?.args.includes('http://127.0.0.1:8421'))
    assert.equal(calls[0]?.command.includes('sh'), false)
  }
  assert.equal(boot.optionsOf(['--no-open', '--prepare-only']).open, false)
  assert.throws(() => boot.optionsOf(['--port', 'abc']), /--port/)
  assert.throws(() => boot.optionsOf(['--prepare']), /Unknown/)
})

test('requireNode gates on the major version alone, with the message main() and setup.mjs both use', () => {
  assert.doesNotThrow(() => boot.requireNode('20.0.0'))
  assert.doesNotThrow(() => boot.requireNode('22.22.3'))
  assert.doesNotThrow(() => boot.requireNode('99.0.0'))
  for (const version of ['19.9.9', '18.20.4', '8.0.0']) {
    assert.throws(() => boot.requireNode(version), /Node\.js 20 or newer is required/)
    try { boot.requireNode(version) } catch (error) { assert.ok(error instanceof boot.BootstrapError) }
  }
})

test('a live setup lock names the lock file path and the exact way out', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  mkdirSync(f.ctx.state, { recursive: true })
  const lockFile = join(f.ctx.state, 'setup.lock')
  writeFileSync(lockFile, JSON.stringify({ pid: process.pid, id: 'other' }))
  let failure: unknown
  try { await boot.prepare(f.ctx) } catch (error) { failure = error }
  assert.ok(failure instanceof Error, 'prepare() must refuse rather than proceed past a live lock')
  const message = (failure as Error).message
  assert.ok(message.includes(lockFile), 'the lock file path must be named, not just "a lock"')
  assert.ok(message.includes(`If no setup is running, delete ${lockFile} and run npm run setup again.`),
    'the way out has to be a literal command naming the path, not a description of being blocked')
})

test('real isolated Python validation rejects an unsatisfied package version', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  mkdirSync(join(f.ctx.state, 'venvs'), { recursive: true })
  const location = join(f.ctx.state, 'venvs', 'validation')
  const result = await boot.runCommand('python3', ['-m', 'venv', location], { quiet: true, timeout: 45000 })
  assert.equal(result.code, 0, result.output)
  const python = process.platform === 'win32' ? join(location, 'Scripts', 'python.exe') : join(location, 'bin', 'python')
  const ctx = { ...f.ctx, run: boot.runCommand }
  const version = await boot.runCommand(python, ['-c', 'from importlib.metadata import version; print(version("pip"))'], { quiet: true })
  writeFileSync(join(f.root, 'requirements.lock'), `pip==${version.output.trim()}\n`)
  writeFileSync(join(f.root, 'pyproject.toml'), '[project]\nname="fixture"\nversion="0.1"\ndependencies=["pip>=1"]\n')
  assert.equal(await boot.pythonHealthy(ctx, python), true)
  writeFileSync(join(f.root, 'requirements.lock'), 'pip==99999\n')
  assert.equal(await boot.pythonHealthy(ctx, python), false, 'compatible direct minimum cannot hide lock drift')
  writeFileSync(join(f.root, 'requirements.lock'), '# missing direct dependency\n')
  assert.equal(await boot.pythonHealthy(ctx, python), false, 'direct dependencies must appear in the lock')
  writeFileSync(join(f.root, 'requirements.lock'), `pip==${version.output.trim()}\nmissing-platform-package==1.0 ; sys_platform == 'unsupported-platform'\n`)
  assert.equal(await boot.pythonHealthy(ctx, python), true, 'inapplicable platform dependencies are skipped')
  writeFileSync(join(f.root, 'requirements.lock'), 'pip>=1\n')
  assert.equal(await boot.pythonHealthy(ctx, python), false, 'nonexact lock entries must be refused')
  writeFileSync(join(f.root, 'requirements.lock'), `pip==${version.output.trim()}\n`)
  writeFileSync(join(f.root, 'pyproject.toml'), '[project]\nname="fixture"\nversion="0.1"\ndependencies=["pip>=99999"]\n')
  assert.equal(await boot.pythonHealthy(ctx, python), false)
})

test('the shipped runtime lock has only exact requirements with SHA-256 artifact hashes', () => {
  const text = readFileSync(new URL('../../requirements.lock', import.meta.url), 'utf8')
  const records = text.replace(/\\\r?\n\s*/g, ' ').split('\n').map((line) => line.trim()).filter((line) => line && !line.startsWith('#'))
  assert.ok(records.length > 5)
  for (const record of records) {
    assert.match(record, /^[a-zA-Z0-9_.-]+==[^\s;*]+(?:\s*;[^\n]+)?\s+--hash=sha256:[a-f0-9]{64}/)
    assert.doesNotMatch(record, /(?:https?:\/\/|file:|--index|--extra|--find-links)/)
    assert.doesNotMatch(record, /^pytest[=\s]/)
  }
  assert.ok(records.some((line) => line.startsWith('uvloop==') && line.includes("sys_platform != 'win32'")))
})

test('unverified startup ends its child without opening a browser or publishing a service', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const installed = await boot.prepare(f.ctx)
  let child: ReturnType<typeof spawn> | undefined
  let opened = false
  await assert.rejects(boot.launch(f.ctx, installed, { open: true, port: 18000 }, {
    spawnServer: () => { child = spawn(process.execPath, ['-e', 'setInterval(()=>{},1000)'], { stdio: 'ignore' }); return child },
    probe: async () => false,
    wait: async () => {},
    open: async () => { opened = true; return true },
  }), /verified local service/)
  assert.equal(opened, false)
  assert.ok(child?.exitCode !== null || child?.signalCode !== null)
  assert.equal(existsSync(f.ctx.service), false)
  assert.equal(existsSync(join(f.ctx.state, 'launch.lock')), false)
})

test('no-open can reuse only an identified running installation without spawning', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const installed = await boot.prepare(f.ctx)
  writeFileSync(f.ctx.service, JSON.stringify({ port: 18000, instanceId: 'known', python: installed.python, buildFingerprint: installed.buildFingerprint, applicationFingerprint: installed.applicationFingerprint }))
  const result = await boot.launch(f.ctx, installed, { open: false, port: 18000 }, {
    probe: async (_url: string, instanceId: string) => instanceId === 'known',
    spawnServer: () => { throw new Error('must not spawn a second server') },
    open: async () => { throw new Error('must not open a browser') },
  })
  assert.equal(result, 0)
  assert.equal(existsSync(f.ctx.service), true)
})

test('backend-only source updates refuse stale service reuse without installing or stopping it', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  mkdirSync(join(f.root, 'server'))
  writeFileSync(join(f.root, 'server', 'app.py'), 'VERSION = 1')
  const first = await boot.prepare(f.ctx)
  const record = { port: 18000, instanceId: 'known', python: first.python, buildFingerprint: first.buildFingerprint, applicationFingerprint: first.applicationFingerprint }
  writeFileSync(f.ctx.service, JSON.stringify(record))
  writeFileSync(join(f.root, 'server', 'app.py'), 'VERSION = 2')
  f.calls.length = 0
  const updated = await boot.prepare(f.ctx, { check: true })
  assert.notEqual(updated.applicationFingerprint, first.applicationFingerprint)
  assert.equal(updated.python, first.python)
  assert.equal(updated.buildFingerprint, first.buildFingerprint)
  assert.equal(f.calls.some((call) => call.args.includes('install') || call.args.includes('build')), false)
  await assert.rejects(boot.launch(f.ctx, updated, { open: false, port: 18000 }, {
    probe: async () => true,
    spawnServer: () => { throw new Error('must not spawn or stop any service') },
    open: async () => { throw new Error('must not open') },
  }), /Stop it in its terminal, then run npm start/)
  assert.deepEqual(JSON.parse(readFileSync(f.ctx.service, 'utf8')), record)
  const repaired = await boot.prepare(f.ctx)
  assert.equal(JSON.parse(readFileSync(f.ctx.manifest, 'utf8')).applicationFingerprint, updated.applicationFingerprint)
  mkdirSync(join(f.root, 'server', '__pycache__'))
  writeFileSync(join(f.root, 'server', '__pycache__', 'app.pyc'), 'cache')
  writeFileSync(join(f.root, 'server', 'model.safetensors'), 'model')
  assert.equal(boot.fingerprints(f.root).application, repaired.applicationFingerprint)
})

test('hash-checked pip installation rejects changed artifact bytes before installing', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const location = join(f.temporary, 'hash-venv')
  const created = await boot.runCommand('python3', ['-m', 'venv', location], { quiet: true, timeout: 45000 })
  assert.equal(created.code, 0, created.output)
  const python = process.platform === 'win32' ? join(location, 'Scripts', 'python.exe') : join(location, 'bin', 'python')
  const wheels = join(f.temporary, 'wheels')
  mkdirSync(wheels)
  const built = await boot.runCommand(python, ['-c', `
import pathlib, sys, zipfile
wheel = pathlib.Path(sys.argv[1]) / 'castden_hash_fixture-1.0-py3-none-any.whl'
with zipfile.ZipFile(wheel, 'w') as out:
    out.writestr('castden_hash_fixture.py', 'VALUE = 1')
    out.writestr('castden_hash_fixture-1.0.dist-info/METADATA', 'Metadata-Version: 2.1\\nName: castden-hash-fixture\\nVersion: 1.0\\n')
    out.writestr('castden_hash_fixture-1.0.dist-info/WHEEL', 'Wheel-Version: 1.0\\nGenerator: fixture\\nRoot-Is-Purelib: true\\nTag: py3-none-any\\n')
    out.writestr('castden_hash_fixture-1.0.dist-info/RECORD', '')
`, wheels], { quiet: true })
  assert.equal(built.code, 0, built.output)
  const lockfile = join(f.temporary, 'hash-requirements.txt')
  writeFileSync(lockfile, `castden-hash-fixture==1.0 --hash=sha256:${'0'.repeat(64)}\n`)
  const attempt = await boot.runCommand(python, ['-m', 'pip', '--isolated', 'install', '--no-index', '--find-links', wheels, '--require-hashes', '-r', lockfile], { quiet: true })
  assert.notEqual(attempt.code, 0)
  assert.match(attempt.output, /DO NOT MATCH THE HASHES/)
  const absent = await boot.runCommand(python, ['-c', 'import importlib.util; assert importlib.util.find_spec("castden_hash_fixture") is None'], { quiet: true })
  assert.equal(absent.code, 0)
})

const sha256 = (value: Buffer) => createHash('sha256').update(value).digest('hex')
function syntheticArchive(format: 'tar.gz' | 'zip' = 'tar.gz', type = '0') {
  const binary = Buffer.from('verified executable fixture')
  const member = format === 'zip' ? 'uv.exe' : 'uv-fixture/uv'
  let archive: Buffer
  if (format === 'tar.gz') {
    const header = Buffer.alloc(512)
    header.write(member)
    header.write(`${binary.length.toString(8).padStart(11, '0')}\0`, 124)
    header.fill(32, 148, 156)
    header.write(type, 156)
    header.write('ustar\0', 257)
    const checksum = header.reduce((sum, value) => sum + value, 0)
    header.write(`${checksum.toString(8).padStart(6, '0')}\0 `, 148)
    archive = gzipSync(Buffer.concat([header, binary, Buffer.alloc((512 - binary.length % 512) % 512 + 1024)]))
  } else {
    const name = Buffer.from(member)
    const compressed = deflateRawSync(binary)
    const local = Buffer.alloc(30)
    local.writeUInt32LE(0x04034b50)
    local.writeUInt16LE(20, 4)
    local.writeUInt16LE(8, 8)
    local.writeUInt32LE(compressed.length, 18)
    local.writeUInt32LE(binary.length, 22)
    local.writeUInt16LE(name.length, 26)
    const entry = Buffer.alloc(46)
    entry.writeUInt32LE(0x02014b50)
    entry.writeUInt16LE(20, 6)
    entry.writeUInt16LE(8, 10)
    entry.writeUInt32LE(compressed.length, 20)
    entry.writeUInt32LE(binary.length, 24)
    entry.writeUInt16LE(name.length, 28)
    const footer = Buffer.alloc(22)
    footer.writeUInt32LE(0x06054b50)
    footer.writeUInt16LE(1, 8); footer.writeUInt16LE(1, 10)
    footer.writeUInt32LE(entry.length + name.length, 12)
    footer.writeUInt32LE(local.length + name.length + compressed.length, 16)
    archive = Buffer.concat([local, name, compressed, entry, name, footer])
  }
  const assetName = `uv-fixture.${format}`
  const asset = {
    asset: assetName, member, bytes: archive.length, sha256: sha256(archive),
    binaryBytes: binary.length, binarySha256: sha256(binary),
    url: `https://github.com/astral-sh/uv/releases/download/${managed.UV_RELEASE.version}/${assetName}`,
  }
  return { archive, binary, asset }
}

test('pinned uv manifest covers supported architectures with exact official asset and binary hashes', () => {
  assert.equal(managed.UV_RELEASE.version, '0.10.7')
  assert.deepEqual(Object.keys(managed.UV_RELEASE.assets).sort(), ['darwin-arm64', 'darwin-x64', 'linux-arm64', 'linux-x64', 'win32-arm64', 'win32-x64'])
  for (const [platform, arch] of [['darwin', 'arm64'], ['darwin', 'x64'], ['linux', 'arm64'], ['linux', 'x64'], ['win32', 'arm64'], ['win32', 'x64']]) {
    const asset = managed.uvAsset(platform, arch)
    assert.equal(asset.url, `https://github.com/astral-sh/uv/releases/download/0.10.7/${asset.asset}`)
    assert.match(asset.sha256, /^[a-f0-9]{64}$/)
    assert.match(asset.binarySha256, /^[a-f0-9]{64}$/)
    assert.ok(asset.bytes > 10000000 && asset.bytes < 32 * 1024 * 1024)
    assert.ok(asset.binaryBytes > asset.bytes && asset.binaryBytes < 80 * 1024 * 1024)
    if (platform === 'linux') assert.match(asset.asset, /linux-musl/)
  }
  assert.throws(() => managed.uvAsset('linux', 'riscv64'), /automatic installation is unavailable/)
})

test('archive decoding verifies both byte identities and accepts only the pinned regular executable', () => {
  for (const format of ['tar.gz', 'zip'] as const) {
    const f = syntheticArchive(format)
    assert.deepEqual(managed.extractUv(f.archive, f.asset), f.binary)
    const changed = Buffer.from(f.archive); changed[0] = changed[0]! ^ 1
    assert.throws(() => managed.extractUv(changed, f.asset), /Archive integrity/)
    assert.throws(() => managed.extractUv(f.archive, { ...f.asset, binarySha256: '0'.repeat(64) }), /Executable integrity/)
    assert.throws(() => managed.extractUv(f.archive, { ...f.asset, member: '../uv' }), /manifest is invalid/)
    assert.throws(() => managed.extractUv(f.archive, { ...f.asset, member: 'absent' }), /missing/)
    assert.throws(() => managed.extractUv(f.archive.subarray(0, -1), f.asset), /Archive integrity/)
  }
  const symlink = syntheticArchive('tar.gz', '2')
  assert.throws(() => managed.extractUv(symlink.archive, symlink.asset), /executable entry is invalid/)
  const zip = syntheticArchive('zip')
  const directory = zip.archive.readUInt32LE(zip.archive.length - 6)
  zip.archive.writeUInt16LE(1, directory + 8)
  zip.asset.sha256 = sha256(zip.archive)
  assert.throws(() => managed.extractUv(zip.archive, zip.asset), /executable entry is invalid/)
})

test('uv download bounds size, hashes, redirects and elapsed time before exposing bytes', async () => {
  const f = syntheticArchive()
  const response = (bytes = f.archive) => new Response(Uint8Array.from(bytes))
  assert.deepEqual(await managed.downloadUv(f.asset, { fetcher: async () => response() }), f.archive)
  await assert.rejects(managed.downloadUv(f.asset, { fetcher: async () => response(Buffer.concat([f.archive, Buffer.from('extra')])) }), /size limit/)
  await assert.rejects(managed.downloadUv(f.asset, { fetcher: async () => response(f.archive.subarray(1)) }), /Archive integrity/)
  await assert.rejects(managed.downloadUv({ ...f.asset, sha256: '0'.repeat(64) }, { fetcher: async () => response() }), /Archive integrity/)
  await assert.rejects(managed.downloadUv(f.asset, { fetcher: async () => new Response(null, { status: 302, headers: { location: 'https://untrusted.invalid/uv' } }) }), /unexpected location/)
  await assert.rejects(managed.downloadUv(f.asset, { fetcher: async () => new Response(null, { status: 302, headers: { location: f.asset.url } }) }), /redirect limit/)
  await assert.rejects(managed.downloadUv(f.asset, { fetcher: async () => new Response(null, { status: 503 }) }), /HTTP 503/)
  await assert.rejects(managed.downloadUv(f.asset, { timeout: 10, fetcher: () => new Promise(() => {}) }), /timed out/)
  const requests: string[] = []
  const result = await managed.downloadUv(f.asset, { fetcher: async (url: string, options: RequestInit) => {
    requests.push(url)
    assert.equal(options.redirect, 'manual')
    return requests.length === 1 ? new Response(null, { status: 302, headers: { location: 'https://release-assets.githubusercontent.com/fixture' } }) : response()
  } })
  assert.deepEqual(result, f.archive)
  assert.equal(requests.length, 2)
})

test('private uv cache is reused only after binary verification and repairs corruption atomically', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const sample = syntheticArchive()
  let downloads = 0
  const options = { platform: 'linux', arch: 'x64', asset: sample.asset, fetcher: async () => { downloads += 1; return new Response(Uint8Array.from(sample.archive)) } }
  const executable = await managed.ensureManagedUv(f.ctx, options)
  assert.ok(executable.startsWith(f.ctx.state))
  assert.deepEqual(readFileSync(executable), sample.binary)
  assert.equal(await managed.ensureManagedUv(f.ctx, options), executable)
  assert.equal(downloads, 1)
  writeFileSync(executable, 'damaged')
  await assert.rejects(managed.ensureManagedUv(f.ctx, { ...options, fetcher: async () => new Response(Uint8Array.from(Buffer.alloc(sample.archive.length))) }), /integrity/)
  assert.equal(readFileSync(executable, 'utf8'), 'damaged')
  assert.equal(await managed.ensureManagedUv(f.ctx, options), executable)
  assert.deepEqual(readFileSync(executable), sample.binary)
  assert.equal(downloads, 2)
  assert.equal(existsSync(join(f.root, 'uv')), false)
})

test('Node-only setup bootstraps private uv and Python without inherited indexes or profile changes', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const originalRun = f.ctx.run
  f.ctx.run = async (command: string, args: string[], options: { cwd?: string, env?: Record<string, string> }) => {
    if (['python3', 'python', 'py', 'uv'].includes(command)) {
      f.calls.push({ command, args, ...options })
      return { code: 1, output: 'not found' }
    }
    return originalRun(command, args, options)
  }
  f.ctx.env.PATH = '/fixture/path'
  f.ctx.env.UV_PYTHON_INSTALL_DIR = '/unexpected/location'
  f.ctx.env.UV_INDEX_URL = 'https://untrusted.invalid/simple'
  f.ctx.env.PIP_INDEX_URL = 'https://untrusted.invalid/simple'
  const executable = join(f.ctx.state, 'tools', 'verified-uv')
  let bootstrapCalls = 0
  f.ctx.managedUv = async (received: unknown) => { assert.equal(received, f.ctx); bootstrapCalls += 1; return executable }
  await boot.prepare(f.ctx)
  assert.equal(bootstrapCalls, 1)
  const creation = f.calls.find((call) => call.command === executable)
  assert.ok(creation?.args.includes('--managed-python'))
  assert.ok(creation?.args.includes('--no-config'))
  assert.ok(creation?.args.includes('--no-project'))
  assert.ok(creation?.args.includes('https://pypi.org/simple'))
  assert.equal(creation?.env?.UV_PYTHON_INSTALL_DIR, join(f.ctx.state, 'python'))
  assert.equal(creation?.env?.UV_CACHE_DIR, join(f.ctx.state, 'uv-cache'))
  assert.equal(creation?.env?.UV_PYTHON_BIN_DIR, join(f.ctx.state, 'bin'))
  assert.equal(creation?.env?.UV_INDEX_URL, undefined)
  assert.equal(creation?.env?.PIP_INDEX_URL, undefined)
  assert.equal(creation?.env?.PATH, '/fixture/path')
  assert.equal(f.ctx.env.UV_PYTHON_INSTALL_DIR, '/unexpected/location')
})

test('existing compatible Python avoids any uv bootstrap or managed interpreter download', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  f.ctx.managedUv = async () => { throw new Error('must not download uv') }
  await boot.prepare(f.ctx)
  assert.equal(f.calls.some((call) => call.command === 'uv' || call.args.includes('--managed-python')), false)
})

test('Python without working venv support falls back once to managed Python in a fresh directory', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const originalRun = f.ctx.run
  f.ctx.run = async (command: string, args: string[], options: { cwd?: string, env?: Record<string, string> }) => {
    if (command === 'python3' && args.includes('venv')) {
      f.calls.push({ command, args, ...options })
      return { code: 1, output: 'ensurepip is unavailable' }
    }
    return originalRun(command, args, options)
  }
  await boot.prepare(f.ctx)
  const system = f.calls.filter((call) => call.command === 'python3' && call.args.includes('venv'))
  const managedCreation = f.calls.filter((call) => call.command === 'uv' && call.args.includes('venv'))
  assert.equal(system.length, 1)
  assert.equal(managedCreation.length, 1)
  assert.notEqual(system[0]!.args.at(-1), managedCreation[0]!.args.at(-1))
})

test('POSIX terminal group interruption reaches the isolated service exactly once', { skip: process.platform === 'win32' }, async (t) => {
  const f = fixture(); t.after(f.cleanup)
  mkdirSync(f.ctx.state, { recursive: true })
  const ready = join(f.temporary, 'signal-child.json')
  const result = join(f.temporary, 'signal-result.json')
  const childScript = `
    const fs = require('node:fs');
    let signals = 0, timer;
    process.on('SIGINT', () => {
      signals += 1;
      timer ||= setTimeout(() => { fs.writeFileSync(${JSON.stringify(result)}, JSON.stringify({ signals })); process.exit(0); }, 100);
    });
    fs.writeFileSync(${JSON.stringify(ready)}, JSON.stringify({pid: process.pid}));
    setInterval(() => {}, 1000);
  `
  const workerScript = `
    import { spawn } from 'node:child_process';
    import { existsSync } from 'node:fs';
    import { context, launch } from ${JSON.stringify(new URL('../../scripts/lib/bootstrap.mjs', import.meta.url).href)};
    const ctx = context({ root: ${JSON.stringify(f.root)}, env: { CASTDEN_BOOTSTRAP_HOME: ${JSON.stringify(join(f.temporary, 'runtime'))} }, log: text => { if (text.includes('Castmaker is ready:')) process.stdout.write('READY\\n'); } });
    process.exitCode = await launch(ctx, { python: process.execPath, buildFingerprint: 'fixture', applicationFingerprint: 'fixture' }, { open: false, port: 18000 }, {
      spawnServer: (_python, _args, options) => {
        if (!options.detached) throw new Error('service must be in a separate process group');
        return spawn(process.execPath, ['-e', ${JSON.stringify(childScript)}], { ...options, stdio: 'ignore' });
      },
      probe: async () => existsSync(${JSON.stringify(ready)}),
    });
  `
  const worker = spawn(process.execPath, ['--input-type=module', '-e', workerScript], { detached: true, stdio: ['ignore', 'pipe', 'pipe'] })
  t.after(() => {
    if (worker.exitCode === null && worker.pid) { try { process.kill(-worker.pid, 'SIGKILL') } catch {                       } }
    if (existsSync(ready)) { try { process.kill(JSON.parse(readFileSync(ready, 'utf8')).pid, 'SIGKILL') } catch {                       } }
  })
  let output = ''
  const complete = new Promise<number | null>((accept) => worker.once('close', accept))
  await new Promise<void>((accept, reject) => {
    const timer = setTimeout(() => reject(new Error(`worker did not become ready: ${output}`)), 5000)
    worker.stdout?.on('data', (data) => { output += data.toString(); if (output.includes('READY')) { clearTimeout(timer); accept() } })
    worker.stderr?.on('data', (data) => { output += data.toString() })
    worker.once('error', reject)
    worker.once('close', () => { clearTimeout(timer); if (!output.includes('READY')) reject(new Error(output)) })
  })
  assert.ok(worker.pid)
  process.kill(-worker.pid, 'SIGINT')
  assert.equal(await complete, 0)
  assert.deepEqual(JSON.parse(readFileSync(result, 'utf8')), { signals: 1 })
})

test('SIGQUIT reaches the isolated service too, not just SIGINT/SIGTERM/SIGHUP', { skip: process.platform === 'win32' }, async (t) => {
  const f = fixture(); t.after(f.cleanup)
  mkdirSync(f.ctx.state, { recursive: true })
  const ready = join(f.temporary, 'sigquit-child.json')
  const result = join(f.temporary, 'sigquit-result.json')
  const childScript = `
    const fs = require('node:fs');
    let signals = 0, timer;
    process.on('SIGQUIT', () => {
      signals += 1;
      timer ||= setTimeout(() => { fs.writeFileSync(${JSON.stringify(result)}, JSON.stringify({ signals })); process.exit(0); }, 100);
    });
    fs.writeFileSync(${JSON.stringify(ready)}, JSON.stringify({pid: process.pid}));
    setInterval(() => {}, 1000);
  `
  const workerScript = `
    import { spawn } from 'node:child_process';
    import { existsSync } from 'node:fs';
    import { context, launch } from ${JSON.stringify(new URL('../../scripts/lib/bootstrap.mjs', import.meta.url).href)};
    const ctx = context({ root: ${JSON.stringify(f.root)}, env: { CASTDEN_BOOTSTRAP_HOME: ${JSON.stringify(join(f.temporary, 'runtime'))} }, log: text => { if (text.includes('Castmaker is ready:')) process.stdout.write('READY\\n'); } });
    process.exitCode = await launch(ctx, { python: process.execPath, buildFingerprint: 'fixture', applicationFingerprint: 'fixture' }, { open: false, port: 18001 }, {
      spawnServer: (_python, _args, options) => {
        if (!options.detached) throw new Error('service must be in a separate process group');
        return spawn(process.execPath, ['-e', ${JSON.stringify(childScript)}], { ...options, stdio: 'ignore' });
      },
      probe: async () => existsSync(${JSON.stringify(ready)}),
    });
  `
  const worker = spawn(process.execPath, ['--input-type=module', '-e', workerScript], { detached: true, stdio: ['ignore', 'pipe', 'pipe'] })
  t.after(() => {
    if (worker.exitCode === null && worker.pid) { try { process.kill(-worker.pid, 'SIGKILL') } catch {                       } }
    if (existsSync(ready)) { try { process.kill(JSON.parse(readFileSync(ready, 'utf8')).pid, 'SIGKILL') } catch {                       } }
  })
  let output = ''
  const complete = new Promise<number | null>((accept) => worker.once('close', accept))
  await new Promise<void>((accept, reject) => {
    const timer = setTimeout(() => reject(new Error(`worker did not become ready: ${output}`)), 5000)
    worker.stdout?.on('data', (data) => { output += data.toString(); if (output.includes('READY')) { clearTimeout(timer); accept() } })
    worker.stderr?.on('data', (data) => { output += data.toString() })
    worker.once('error', reject)
    worker.once('close', () => { clearTimeout(timer); if (!output.includes('READY')) reject(new Error(output)) })
  })
  assert.ok(worker.pid)
  process.kill(-worker.pid, 'SIGQUIT')
  assert.equal(await complete, 0)
  assert.deepEqual(JSON.parse(readFileSync(result, 'utf8')), { signals: 1 },
    'SIGQUIT must reach the service exactly once, the same as the other three')
})

test('only a Python the lock has wheels for is used, so a newer release goes to managed Python', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  await boot.prepare(f.ctx)
  const probe = f.calls.find((call) => call.args[0] === '-c' && call.args[1]?.includes('sys.executable'))
  assert.ok(probe?.args[1]?.includes('(3, 11) <= sys.version_info[:2] <= (3, 14)'))
})

test('a computer Python that cannot install the lock falls back to managed Python and leaves no broken environment', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const originalRun = f.ctx.run
  const first: string[] = []
  f.ctx.run = async (command: string, args: string[], options: { cwd?: string, env?: Record<string, string> }) => {
    if (args.includes('--require-hashes') && first.length === 0) {
      first.push(command)
      f.calls.push({ command, args, ...options })
      return { code: 1, output: 'No matching distribution found for httptools==0.8.0' }
    }
    return originalRun(command, args, options)
  }
  const said: string[] = []
  f.ctx.log = (line: string) => { said.push(line) }
  await boot.prepare(f.ctx)
  assert.equal(f.calls.filter((call) => call.command === 'uv' && call.args.includes('venv')).length, 1)
  assert.ok(said.some((line) => line.includes('No matching distribution')), 'the reason still reaches the terminal')
  assert.equal(existsSync(dirname(dirname(first[0]!))), false, 'the environment that failed was removed')
})

test('the server log keeps this run and the one before it', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  mkdirSync(f.ctx.state, { recursive: true })
  const one = boot.serverLog(f.ctx.state)
  one.write(Buffer.from('first run\n'))
  one.close()
  const two = boot.serverLog(f.ctx.state)
  two.write('second run\n')
  two.close()
  assert.equal(readFileSync(join(f.ctx.state, 'server.log'), 'utf8'), 'second run\n')
  assert.equal(readFileSync(join(f.ctx.state, 'server.previous.log'), 'utf8'), 'first run\n')
})

test('what the server prints reaches the log, and its death is recorded', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const installed = await boot.prepare(f.ctx)
  let seenEnv: Record<string, string> = {}
  await assert.rejects(boot.launch(f.ctx, installed, { open: false, port: 18000 }, {
    spawnServer: (_python: string, _args: string[], options: { env: Record<string, string>, stdio: unknown }) => {
      seenEnv = options.env
      return spawn(process.execPath, ['-e', "console.log('printed to stdout'); console.error('Traceback to stderr'); process.exit(3)"], { stdio: ['ignore', 'pipe', 'pipe'] })
    },
    probe: async () => false,
    wait: async () => { await new Promise((accept) => setTimeout(accept, 50)) },
    open: async () => true,
  }), /verified local service/)
  const saved = readFileSync(join(f.ctx.state, 'server.log'), 'utf8')
  assert.ok(saved.includes('printed to stdout') && saved.includes('Traceback to stderr'))
  assert.ok(saved.includes('stopped with code 3'))
  assert.equal(seenEnv['CASTDEN_SERVER_LOG'], join(f.ctx.state, 'server.log'))
  assert.equal(seenEnv['PYTHONUTF8'], '1')
})


test('a server that asks to restart is started again on the same port and service', async (t) => {
  const f = fixture(); t.after(f.cleanup)
  const installed = await boot.prepare(f.ctx)
  const started: string[][] = []
  const pids: number[] = []
  const result = await boot.launch(f.ctx, installed, { open: false, port: 18000 }, {
    spawnServer: (_command: string, args: string[]) => {
      started.push(args)
      const code = started.length === 1 ? 75 : 0
      const child = spawn(process.execPath, ['-e', `setTimeout(()=>process.exit(${code}),150)`], { stdio: 'ignore' })
      pids.push(child.pid ?? 0)
      return child
    },
    probe: async () => true,
    wait: async () => {},
    open: async () => true,
  })
  assert.equal(result, 0)
  assert.equal(started.length, 2, 'the server is spawned a second time')
  assert.deepEqual(started[0], started[1], 'with the same port')
  assert.equal(existsSync(f.ctx.service), false)
})
