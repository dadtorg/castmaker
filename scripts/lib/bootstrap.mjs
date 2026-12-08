                                                                                      
import { spawn } from 'node:child_process'
import { createHash, randomUUID } from 'node:crypto'
import {
  closeSync, constants, copyFileSync, existsSync, lstatSync, mkdirSync, openSync, readFileSync, readdirSync,
  realpathSync, renameSync, rmSync, unlinkSync, writeFileSync, writeSync, chmodSync,
} from 'node:fs'
import { createServer } from 'node:net'
import { homedir } from 'node:os'
import { dirname, isAbsolute, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { ensureManagedUv } from './managed-uv.mjs'
import { Refusal, webDependencies } from './toolchain.mjs'

export const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '../..')
const sleep = (ms) => new Promise((accept) => setTimeout(accept, ms))
const PYTHON_PROBE = 'import sys; assert (3, 11) <= sys.version_info[:2] <= (3, 14); print(sys.executable)'
const PYTHON_CHECK = `
import importlib, importlib.metadata as meta, json, pathlib, sys, tomllib
from pip._vendor.packaging.requirements import Requirement
from pip._vendor.packaging.utils import canonicalize_name
assert sys.version_info >= (3, 11), 'Python 3.11 or newer is required'
assert sys.prefix != sys.base_prefix, 'An isolated Python environment is required'
assert pathlib.Path(sys.prefix).resolve().is_relative_to(pathlib.Path(sys.argv[1]).resolve())
project = tomllib.loads(pathlib.Path('pyproject.toml').read_text(encoding='utf-8'))['project']
locked = {}
for line in pathlib.Path('requirements.lock').read_text(encoding='utf-8').splitlines():
    if not line or line[0].isspace() or line.startswith('#'):
        continue
    req = Requirement(line.rstrip().removesuffix(chr(92)).strip())
    specs = list(req.specifier)
    assert req.url is None and len(specs) == 1 and specs[0].operator == '==' and '*' not in specs[0].version, 'Lock entries must use exact package versions'
    if req.marker and not req.marker.evaluate():
        continue
    assert req.specifier.contains(meta.version(req.name), prereleases=True), f'{req.name} differs from the runtime lock'
    locked[canonicalize_name(req.name)] = req
mapping = meta.packages_distributions()
aliases = {'pillow': 'PIL', 'pyyaml': 'yaml'}
for text in project.get('dependencies', []):
    req = Requirement(text)
    if req.marker and not req.marker.evaluate():
        continue
    assert canonicalize_name(req.name) in locked, f'{req.name} is missing from the runtime lock'
    installed = meta.version(req.name)
    assert req.specifier.contains(installed, prereleases=True), f'{req.name} version is incompatible'
    normalized = req.name.lower().replace('-', '_')
    modules = [name for name, distributions in mapping.items()
               if any(d.lower().replace('-', '_') == normalized for d in distributions)]
    module = aliases.get(req.name.lower()) or next((name for name in modules if not name.startswith('_')), normalized)
    importlib.import_module(module)
print(json.dumps({'python': sys.version.split()[0]}))
`
const PREPARE_DATA = `
from installer import environment, runtime
settings = environment.load()
directory = runtime.data_directory(settings)
assert not runtime.is_inside_checkout(directory), 'FARM_DATA must point outside this checkout'
from installer.managed.store import _refuse_outside_windows_profile
_refuse_outside_windows_profile(directory)
directory.mkdir(parents=True, exist_ok=True)
(directory / runtime.FRAMES).mkdir(exist_ok=True)
problem = runtime.writable(directory)
assert not problem, problem
`
const WEB_CHECK = `
import { createRequire } from 'node:module';
const require = createRequire(process.cwd() + '/package.json');
for (const name of ['react', 'react-dom', 'typescript', 'vite', '@vitejs/plugin-react', 'esbuild']) require.resolve(name);
require('esbuild').transformSync('let x = 1');
await import('vite');
`

export class BootstrapError extends Error {}

                                                                              
                                                                          
                                                                               
                                                                              
                                                                 
export function requireNode(version = process.versions.node) {
  if (Number(String(version).split('.')[0]) < 20) {
    throw new BootstrapError('Node.js 20 or newer is required. Install a current LTS release from https://nodejs.org/.')
  }
}

export function optionsOf(args) {
  const options = { open: true, check: false, prepareOnly: false, port: 8421 }
  for (let at = 0; at < args.length; at += 1) {
    const arg = args[at]
    if (arg === '--no-open') options.open = false
    else if (arg === '--check') options.check = true
    else if (arg === '--prepare-only') options.prepareOnly = true
    else if (arg === '--port') {
      const raw = args[++at]
      if (!/^\d+$/.test(raw ?? '') || Number(raw) < 1024 || Number(raw) > 65535) {
        throw new BootstrapError('--port needs a number between 1024 and 65535.')
      }
      options.port = Number(raw)
    } else throw new BootstrapError(`Unknown option: ${arg}. Use --no-open, --check, --prepare-only, or --port NUMBER.`)
  }
  return options
}

export function appData(env = process.env, platform = process.platform, home = homedir()) {
  if (platform === 'darwin') return join(home, 'Library', 'Application Support', 'castden')
  if (platform === 'win32') {
    if (!env.LOCALAPPDATA) throw new BootstrapError('LOCALAPPDATA is missing. Open a normal Windows terminal and try again.')
    return join(env.LOCALAPPDATA, 'castden')
  }
  return join(env.XDG_DATA_HOME || join(home, '.local', 'share'), 'castden')
}

function inside(child, parent) {
  const path = relative(parent, child)
  return path === '' || (!path.startsWith('..') && !isAbsolute(path))
}

function canonical(path) {
  if (existsSync(path)) return realpathSync(path)
  const parent = dirname(path)
  return parent === path ? path : join(canonical(parent), relative(parent, path))
}

export function context({ root = ROOT, env = process.env, run = runCommand, log = console.log, managedUv = ensureManagedUv, checkWebToolchain = repairWebToolchain } = {}) {
  root = realpathSync(root)
  const identity = createHash('sha256').update(root).digest('hex').slice(0, 16)
  const base = canonical(resolve(env.CASTDEN_BOOTSTRAP_HOME || join(appData(env), 'bootstrap')))
  const state = join(base, identity)
  if (inside(base, root)) throw new BootstrapError('CASTDEN_BOOTSTRAP_HOME must point outside this checkout.')
  const clean = { ...env, PYTHONUNBUFFERED: '1', PYTHONNOUSERSITE: '1', PYTHONDONTWRITEBYTECODE: '1', PYTHONOPTIMIZE: '0', PIP_DISABLE_PIP_VERSION_CHECK: '1', PIP_CONFIG_FILE: process.platform === 'win32' ? 'NUL' : '/dev/null' }
  for (const key of ['PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV', 'PIP_TARGET', 'PIP_PREFIX', 'PIP_USER']) delete clean[key]
  return { root, state, env: clean, run, log, managedUv, checkWebToolchain, manifest: join(state, 'installation.json'), service: join(state, 'service.json') }
}

                                                                                
                                                                         
                                                                               
                                                                            
                                                                           
                                                                           
                                                          
  
                                                                           
                                                                      
                                                                        
                                                                          
                                                                            
                                                                                
                                                                        
export function repairWebToolchain(ctx, { platform = process.platform, check = webDependencies } = {}) {
  if (platform === 'win32') return
  try {
    check(join(ctx.root, 'web'))
  } catch (error) {
    if (error instanceof Refusal) throw new BootstrapError([error.headline, '', ...error.remedy].join('\n'))
    throw error
  }
}

function readJson(path) {
  try { return JSON.parse(readFileSync(path, 'utf8')) } catch { return null }
}

function saveJson(path, value) {
  const temporary = `${path}.${randomUUID()}.tmp`
  writeFileSync(temporary, `${JSON.stringify(value, null, 2)}\n`, { mode: 0o600 })
  renameSync(temporary, path)
}

function digestFiles(root, files) {
  const hash = createHash('sha256').update(`${process.platform}-${process.arch}`)
  for (const name of files) {
    hash.update(name)
    if (existsSync(join(root, name))) hash.update(readFileSync(join(root, name)))
  }
  return hash.digest('hex')
}

function sourceFiles(path, prefix = '') {
  if (!existsSync(path)) return []
  return readdirSync(path, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name)).flatMap((entry) => {
    const name = join(prefix, entry.name)
    return entry.isDirectory() ? sourceFiles(join(path, entry.name), name) : [name]
  })
}

function runtimeFiles(path, prefix = '') {
  if (!existsSync(path)) return []
  const excluded = new Set(['__pycache__', 'cache', 'caches', 'private', 'data', 'models', 'node_modules'])
  return readdirSync(path, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name)).flatMap((entry) => {
    if (entry.name.startsWith('.') || excluded.has(entry.name) || entry.isSymbolicLink()) return []
    const name = join(prefix, entry.name)
    return entry.isDirectory() ? runtimeFiles(join(path, entry.name), name)
      : /\.(?:py|json|ya?ml|toml|sql|html|j2|txt)$/.test(entry.name) ? [name] : []
  })
}

export function fingerprints(root) {
  return {
    python: digestFiles(root, ['pyproject.toml', 'requirements.lock', 'uv.lock']),
    web: digestFiles(root, ['web/package.json', 'web/package-lock.json']).concat(`:${process.version}`),
    application: digestFiles(root, ['server', 'farm', 'installer', 'worlds', 'engine', 'packages'].flatMap((directory) =>
      runtimeFiles(join(root, directory)).map((file) => join(directory, file)))),
    build: digestFiles(root, ['web/package.json', 'web/package-lock.json', 'web/index.html', 'web/tsconfig.json', 'web/vite.config.ts',
      ...sourceFiles(join(root, 'web', 'src')).map((file) => join('web', 'src', file)),
      ...sourceFiles(join(root, 'web', 'public')).map((file) => join('web', 'public', file))]),
  }
}

function buildDigest(root) {
  const dist = join(root, 'web', 'dist')
  return existsSync(join(dist, 'index.html')) ? digestFiles(dist, sourceFiles(dist)) : ''
}

                                                                                 
export function runCommand(command, args, { cwd, env = process.env, quiet = false, timeout = 600000 } = {}) {
  return new Promise((accept) => {
    let output = ''
    let timedOut = false
    let forceTimer
    const child = spawn(command, args, { cwd, env, windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] })
    const append = (chunk) => {
      const text = chunk.toString()
      output = (output + text).slice(-16000)
      if (!quiet) process.stdout.write(text)
    }
    child.stdout?.on('data', append)
    child.stderr?.on('data', append)
    const timer = setTimeout(() => {
      timedOut = true
      child.kill()
      forceTimer = setTimeout(() => child.kill('SIGKILL'), 3000)
    }, timeout)
    const complete = (code, text = output) => {
      clearTimeout(timer)
      clearTimeout(forceTimer)
      accept({ code, output: text })
    }
    child.once('error', (error) => complete(1, error.message))
    child.once('close', (code) => complete(timedOut ? 124 : (code ?? 1), timedOut ? `Timed out. ${output}` : output))
  })
}

async function checked(ctx, command, args, label, extra = {}) {
  const result = await ctx.run(command, args, { cwd: ctx.root, env: ctx.env, ...extra })
  if (result.code !== 0) throw new BootstrapError(`${label} did not finish. Run npm run setup again to retry.\n${result.output.trim()}`)
  return result
}

export async function pythonHealthy(ctx, python) {
  if (!python || !inside(resolve(python), ctx.state)) return false
  const result = await ctx.run(python, ['-c', PYTHON_CHECK, ctx.state], { cwd: ctx.root, env: ctx.env, quiet: true, timeout: 45000 })
  if (result.code !== 0) return false
  return (await ctx.run(python, ['-m', 'pip', 'check'], { cwd: ctx.root, env: ctx.env, quiet: true, timeout: 45000 })).code === 0
}

function npmInvocation(ctx, args) {
  const cli = ctx.env.npm_execpath
  if (cli && existsSync(cli) && /\.(?:c?js|mjs)$/.test(cli)) return [process.execPath, [cli, ...args]]
  if (process.platform === 'win32') {
    const bundled = join(dirname(process.execPath), 'node_modules', 'npm', 'bin', 'npm-cli.js')
    if (existsSync(bundled)) return [process.execPath, [bundled, ...args]]
    throw new BootstrapError('Run this command through npm: npm run setup.')
  }
  return ['npm', args]
}

async function webHealthy(ctx) {
  const [command, args] = npmInvocation(ctx, ['ls', '--depth=0', '--json'])
  if ((await ctx.run(command, args, { cwd: join(ctx.root, 'web'), env: ctx.env, quiet: true, timeout: 45000 })).code !== 0) return false
  return (await ctx.run(process.execPath, ['--input-type=module', '-e', WEB_CHECK], {
    cwd: join(ctx.root, 'web'), env: ctx.env, quiet: true, timeout: 45000,
  })).code === 0
}

function removeQuietly(path) {
  try { rmSync(path, { recursive: true, force: true, maxRetries: 3 }) } catch {}
}

async function installLocked(ctx, python, destination) {
  const install = ['-m', 'pip', '--isolated', 'install', '--no-input', '--prefix', destination, '--index-url', 'https://pypi.org/simple']
  await checked(ctx, python, [...install, '--require-hashes', '--only-binary=:all:', '-r', join(ctx.root, 'requirements.lock')], 'Installing locked Python dependencies')
  await checked(ctx, python, [...install, '--no-deps', '-e', ctx.root], 'Installing the local Python project')
  if (!await pythonHealthy(ctx, python)) throw new BootstrapError('Python dependencies did not pass validation. Run npm run setup again to repair the environment.')
}

async function makePython(ctx, fingerprint) {
  const environmentPath = () => join(ctx.state, 'venvs', `${fingerprint.slice(0, 12)}-${randomUUID().slice(0, 8)}`)
  const interpreterPath = (directory) => process.platform === 'win32' ? join(directory, 'Scripts', 'python.exe') : join(directory, 'bin', 'python')
  let destination = environmentPath()
  mkdirSync(dirname(destination), { recursive: true, mode: 0o700 })
  let interpreter = null
  for (const [command, prefix] of [['python3', []], ['python', []], ['py', ['-3']]]) {
    const probe = await ctx.run(command, [...prefix, '-c', PYTHON_PROBE], { cwd: ctx.root, env: ctx.env, quiet: true, timeout: 10000 })
    if (probe.code === 0) { interpreter = [command, prefix]; break }
  }
  if (interpreter) {
    const created = await ctx.run(interpreter[0], [...interpreter[1], '-m', 'venv', destination], { cwd: ctx.root, env: ctx.env })
    const usable = created.code === 0 && (await ctx.run(interpreterPath(destination), ['-m', 'pip', '--version'], { cwd: ctx.root, env: ctx.env, quiet: true, timeout: 10000 })).code === 0
    if (usable) {
      try {
        await installLocked(ctx, interpreterPath(destination), destination)
        return interpreterPath(destination)
      } catch (error) {
        if (!(error instanceof BootstrapError)) throw error
        ctx.log(`The Python on this computer cannot install what Castmaker needs. Preparing private managed Python...\n${error.message}`)
      }
    } else {
      ctx.log('The available Python cannot create a complete isolated environment. Preparing private managed Python...')
    }
    removeQuietly(destination)
    interpreter = null
    destination = environmentPath()
  }
  if (!interpreter) {
    const uv = await ctx.run('uv', ['--version'], { cwd: ctx.root, env: ctx.env, quiet: true, timeout: 10000 })
    const executable = uv.code === 0 ? 'uv' : await ctx.managedUv(ctx)
    const uvEnv = Object.fromEntries(Object.entries(ctx.env).filter(([key]) => !key.startsWith('UV_') && !key.startsWith('PIP_')))
    Object.assign(uvEnv, {
      UV_PYTHON_INSTALL_DIR: join(ctx.state, 'python'), UV_CACHE_DIR: join(ctx.state, 'uv-cache'),
      UV_PYTHON_BIN_DIR: join(ctx.state, 'bin'), UV_PYTHON_DOWNLOADS: 'automatic',
    })
    ctx.log('Downloading managed Python 3.12 with uv...')
    await checked(ctx, executable, ['--no-config', 'venv', '--no-project', '--managed-python', '--python', '3.12', '--seed', '--default-index', 'https://pypi.org/simple', destination], 'Creating managed Python', { env: uvEnv })
  }
  const python = interpreterPath(destination)
  try {
    await installLocked(ctx, python, destination)
  } catch (error) {
    removeQuietly(destination)
    throw error
  }
  return python
}

                                                                          
                                                                         
                                                                               
                                                                               
                                                                            
                     
  
                                                                              
                                                                            
                                                                             
                                                                           
                                                
export async function pruneVenvs(ctx, installed, { probe = healthAt } = {}) {
  const venvsDir = join(ctx.state, 'venvs')
  if (!existsSync(venvsDir)) return
  const venvRoot = (pythonPath) => {
    if (typeof pythonPath !== 'string' || pythonPath === '') return null
    const rel = relative(venvsDir, pythonPath)
    if (rel === '' || rel.startsWith('..') || isAbsolute(rel)) return null
    return rel.split(/[\\/]/)[0]
  }
  const keep = new Set()
  const installedRoot = venvRoot(installed.python)
  if (installedRoot) keep.add(installedRoot)
  const service = readJson(ctx.service)
  if (service && Number.isInteger(service.port) && typeof service.instanceId === 'string') {
    const alive = await probe(`http://127.0.0.1:${service.port}`, service.instanceId)
    if (alive) {
      const serviceRoot = venvRoot(service.python)
      if (serviceRoot) keep.add(serviceRoot)
    }
  }
  let entries
  try { entries = readdirSync(venvsDir) } catch { return }
  let removed = 0
  for (const name of entries) {
    const full = join(venvsDir, name)
                                                                          
                                                                          
    let stats
    try { stats = lstatSync(full) } catch { continue }
    if (!stats.isDirectory()) continue
    if (keep.has(name)) continue
    if (!inside(full, venvsDir)) continue                                                     
    try {
      rmSync(full, { recursive: true, force: true })
      removed += 1
    } catch (error) {
      ctx.log(`Could not remove the unused Python environment at ${full}: ${error.message}`)
    }
  }
  if (removed > 0) ctx.log(`Removed ${removed} unused Python environments.`)
}

function lock(ctx, name = 'setup') {
  const file = join(ctx.state, `${name}.lock`)
  const retry = name === 'setup' ? 'npm run setup' : 'npm start'
  if (existsSync(file)) {
    const held = readJson(file)
    if (!Number.isInteger(held?.pid)) throw new BootstrapError(`An unreadable setup lock exists at ${file}. Check that setup is no longer running, then remove that lock file.`)
    try {
      process.kill(held.pid, 0)
      throw new BootstrapError(`Castmaker ${name} is already running for this checkout. Continue in its terminal.\n\nIf no ${name} is running, delete ${file} and run ${retry} again.`)
    }
    catch (error) { if (error.code !== 'ESRCH') throw error }
    unlinkSync(file)
  }
  const id = randomUUID()
  try { writeFileSync(file, JSON.stringify({ pid: process.pid, id }), { flag: 'wx', mode: 0o600 }) }
  catch { throw new BootstrapError(`Another ${name} started for this checkout. Continue in its terminal.`) }
  return () => { if (readJson(file)?.id === id) unlinkSync(file) }
}

export async function prepare(ctx, { check = false } = {}) {
  const wanted = fingerprints(ctx.root)
  let installed = readJson(ctx.manifest) || {}
  const pythonOK = installed.pythonFingerprint === wanted.python && await pythonHealthy(ctx, installed.python)
  const webOK = installed.webFingerprint === wanted.web && await webHealthy(ctx)
  const built = buildDigest(ctx.root)
  const buildOK = built !== '' && installed.buildFingerprint === wanted.build && installed.buildDigest === built
  if (check) {
    if (!pythonOK || !webOK || !buildOK) throw new BootstrapError('Castmaker changed since setup last ran (an update, a first run or a repair). Run npm run setup once; it rebuilds and starts Castmaker.')
    ctx.log('Local prerequisites are ready. npm start opens Castmaker.')
    return { ...installed, applicationFingerprint: wanted.application }
  }
  mkdirSync(ctx.state, { recursive: true, mode: 0o700 })
  if (inside(realpathSync(ctx.state), ctx.root)) throw new BootstrapError('The managed environment must be outside the checkout.')
  const release = lock(ctx)
  try {
    if (!existsSync(join(ctx.root, '.env'))) {
      copyFileSync(join(ctx.root, '.env.example'), join(ctx.root, '.env'), constants.COPYFILE_EXCL)
      chmodSync(join(ctx.root, '.env'), 0o600)
    }
    if (!pythonOK) {
      ctx.log('Preparing isolated Python dependencies...')
      const python = await makePython(ctx, wanted.python)
      installed = { ...installed, python, pythonFingerprint: wanted.python }
      saveJson(ctx.manifest, installed)
      await pruneVenvs(ctx, installed)
    } else ctx.log('Python dependencies verified.')
    await checked(ctx, installed.python, ['-c', PREPARE_DATA], 'Preparing the data directory', { quiet: true })
    if (!webOK) {
      ctx.log('Installing the browser application...')
      const [command, args] = npmInvocation(ctx, ['ci', '--no-audit', '--no-fund'])
      await checked(ctx, command, args, 'Installing browser dependencies', { cwd: join(ctx.root, 'web') })
      if (!await webHealthy(ctx)) throw new BootstrapError('Browser dependencies did not pass validation. Run npm run setup again.')
      installed = { ...installed, webFingerprint: wanted.web, buildFingerprint: '' }
      saveJson(ctx.manifest, installed)
    } else ctx.log('Browser dependencies verified.')
    if (!buildOK || !webOK) {
      ctx.checkWebToolchain(ctx)
      ctx.log('Building the browser application...')
      const [command, args] = npmInvocation(ctx, ['run', 'build'])
      await checked(ctx, command, args, 'Building the browser application', { cwd: join(ctx.root, 'web') })
      if (!existsSync(join(ctx.root, 'web', 'dist', 'index.html'))) throw new BootstrapError('The browser build produced no index.html. Run npm run setup again.')
      installed = { ...installed, buildFingerprint: wanted.build, buildDigest: buildDigest(ctx.root) }
      saveJson(ctx.manifest, installed)
    }
    if (installed.applicationFingerprint !== wanted.application) {
      installed = { ...installed, applicationFingerprint: wanted.application }
      saveJson(ctx.manifest, installed)
    }
    ctx.log('Setup complete. Local dependencies and browser build are ready.')
    return installed
  } finally { release() }
}

export async function healthAt(url, instanceId, fetcher = fetch) {
  try {
    const response = await fetcher(`${url}/api/health`, { signal: AbortSignal.timeout(1500), redirect: 'error' })
    if (!response.ok) return false
    const value = await response.json()
    return value.product === 'castden' && value.ready === true && value.instance_id === instanceId
  } catch { return false }
}

export async function availablePort(first, count = 30) {
  for (let port = first; port < Math.min(first + count, 65536); port += 1) {
    const free = await new Promise((accept) => {
      const probe = createServer()
      probe.once('error', () => accept(false))
      probe.listen(port, '127.0.0.1', () => probe.close(() => accept(true)))
    })
    if (free) return port
  }
  throw new BootstrapError(`No local port is available starting at ${first}. Choose another with --port NUMBER.`)
}

function defaultReadProcVersion() {
  return readFileSync('/proc/version', 'utf8')
}

                                                                           
                                                                
                                                                       
                                                                            
                                                                  
function isWSL(readProcVersion) {
  try { return /microsoft/i.test(readProcVersion()) } catch { return false }
}

export async function openBrowser(url, { platform = process.platform, run = runCommand, readProcVersion = defaultReadProcVersion } = {}) {
                                                                           
                                                                            
                                                                      
                                                                            
                                                                       
                                                                        
                                                                             
                                                                     
  const attempts = platform === 'darwin' ? [['open', [url]]]
    : platform === 'win32' ? [['rundll32.exe', ['url.dll,FileProtocolHandler', url]]]
    : platform === 'linux' && isWSL(readProcVersion)
      ? [['wslview', [url]], ['cmd.exe', ['/c', 'start', '', url]], ['xdg-open', [url]]]
      : [['xdg-open', [url]]]
  for (const [command, args] of attempts) {
    if ((await run(command, args, { quiet: true, timeout: 10000 })).code === 0) return true
  }
  return false
}

export async function launch(ctx, installed, options, { spawnServer = spawn, probe = healthAt, open = openBrowser, wait = sleep } = {}) {
  const release = lock(ctx, 'launch')
  try {
    return await launchLocked(ctx, installed, options, { spawnServer, probe, open, wait, release })
  } finally { release() }
}

const SERVER_LOG_LIMIT = 5_000_000
let relayGuarded = false

export function serverLog(state) {
  const path = join(state, 'server.log')
  const previous = join(state, 'server.previous.log')
  let held = null
  let written = 0
  const start = () => {
    try {
      if (existsSync(path)) renameSync(path, previous)
    } catch {}
    try {
      held = openSync(path, 'a', 0o600)
    } catch { held = null }
    written = 0
  }
  const stop = () => {
    if (held === null) return
    try { closeSync(held) } catch {}
    held = null
  }
  start()
  return {
    path,
    write(chunk) {
      if (held === null) return
      try {
        written += writeSync(held, chunk)
        if (written > SERVER_LOG_LIMIT) { stop(); start() }
      } catch {}
    },
    close: stop,
  }
}

function relay(stream, chunk) {
  try { stream.write(chunk) } catch {}
}

export const RESTART_CODE = 75

async function launchLocked(ctx, installed, options, { spawnServer, probe, open, wait, release }) {
  const current = readJson(ctx.service)
  if (Number.isInteger(current?.port) && current.port >= 1024 && current.port <= 65535 && typeof current.instanceId === 'string') {
    const url = `http://127.0.0.1:${current.port}`
    if (await probe(url, current.instanceId)) {
      if (current.python !== installed.python || current.buildFingerprint !== installed.buildFingerprint
        || current.applicationFingerprint !== installed.applicationFingerprint) {
        throw new BootstrapError(`Castmaker is already running at ${url}. Stop it in its terminal, then run npm start to use the prepared update.`)
      }
      ctx.log(`Castmaker is already running: ${url}`)
      if (options.open && !await open(url)) ctx.log(`Open this address in your browser: ${url}`)
      return 0
    }
  }
  const port = await availablePort(options.port)
  const instanceId = randomUUID()
  const url = `http://127.0.0.1:${port}`
  const log = serverLog(ctx.state)
  if (!relayGuarded) {
    relayGuarded = true
    for (const stream of [process.stdout, process.stderr]) stream.on('error', () => {})
  }
  let child
  let ended = false
  let failed = ''
  let completion
  const spawnOnce = () => {
    ended = false
    failed = ''
    child = spawnServer(installed.python, ['-c', `from server import serve; serve(port=${port})`], {
      cwd: ctx.root, env: { ...ctx.env, CASTDEN_INSTANCE_ID: instanceId, CASTDEN_SERVER_LOG: log.path, PYTHONUTF8: '1' }, stdio: ['inherit', 'pipe', 'pipe'], windowsHide: true,
      detached: process.platform !== 'win32',
    })
    child.stdout?.on('data', (chunk) => { relay(process.stdout, chunk); log.write(chunk) })
    child.stderr?.on('data', (chunk) => { relay(process.stderr, chunk); log.write(chunk) })
    const running = child
    completion = new Promise((accept) => {
      running.once('error', (error) => { failed = error.message; ended = true; log.write(`\n[castmaker] the server could not start: ${error.message}\n`); accept(1) })
      running.once('exit', (code, signal) => {
        ended = true
        const said = code ?? (signal === 'SIGINT' ? 130 : 1)
        const how = said === RESTART_CODE ? 'to restart itself'
          : said === 130 || said === 3221225786 ? 'because its window closed or Ctrl+C was pressed' : `with code ${said}`
        const finish = () => { log.write(`\n[castmaker] the server stopped ${how} at ${new Date().toISOString()}\n`); accept(said) }
        const flushed = setTimeout(finish, 1000)
        running.once('close', () => { clearTimeout(flushed); finish() })
      })
    })
  }
  const ready = async () => {
    for (let attempt = 0; attempt < 120 && !ended; attempt += 1) {
      if (await probe(url, instanceId)) return true
      await wait(250)
    }
    return false
  }
  const stopChild = async () => {
    if (ended) return
    child.kill('SIGTERM')
    const force = setTimeout(() => child.kill('SIGKILL'), 3000)
    await completion
    clearTimeout(force)
  }
  spawnOnce()
  const forwarded = process.platform === 'win32' ? ['SIGINT', 'SIGTERM', 'SIGHUP'] : ['SIGINT', 'SIGTERM', 'SIGHUP', 'SIGQUIT']
  const signals = new Map(forwarded.map((signal) => [signal, () => child.kill(signal)]))
  for (const [signal, handler] of signals) process.on(signal, handler)
  try {
    if (!await ready() || ended) {
      await stopChild()
      throw new BootstrapError(`Castmaker could not start a verified local service. ${failed || `Review the server output above and run npm run setup again. The same output is saved at ${log.path}.`}`)
    }
    saveJson(ctx.service, { port, instanceId, pid: child.pid, python: installed.python, buildFingerprint: installed.buildFingerprint, applicationFingerprint: installed.applicationFingerprint })
    release()
    ctx.log(`\nCastmaker is ready: ${url}\nKeep this terminal open. Press Ctrl+C to stop the local application.\nNext time, run npm start in the Castmaker folder. The cheat sheet is at ${url}/docs/user-guide/cheat-sheet/`)
    if (options.open && !await open(url)) ctx.log(`Open this address in your browser: ${url}`)
    for (;;) {
      const said = await completion
      if (said !== RESTART_CODE) return said
      ctx.log('\nRestarting Castmaker to load the theme…')
      spawnOnce()
      if (!await ready() || ended) {
        await stopChild()
        throw new BootstrapError(`Castmaker could not restart. ${failed || `Run npm start again. The server output is saved at ${log.path}.`}`)
      }
      saveJson(ctx.service, { port, instanceId, pid: child.pid, python: installed.python, buildFingerprint: installed.buildFingerprint, applicationFingerprint: installed.applicationFingerprint })
      ctx.log(`Castmaker is ready again: ${url}`)
    }
  } catch (error) {
    await stopChild()
    throw error
  } finally {
    for (const [signal, handler] of signals) process.off(signal, handler)
    log.close()
    if (readJson(ctx.service)?.instanceId === instanceId) unlinkSync(ctx.service)
  }
}

export async function main(mode, args = process.argv.slice(2)) {
  try {
    requireNode()
    const options = optionsOf(args)
    const ctx = context()
    const installed = await prepare(ctx, { check: options.check })
    if (options.check || options.prepareOnly) return 0
    return await launch(ctx, installed, options)
  } catch (error) {
    const said = error.message || String(error)
    console.error(`\nCastmaker: ${said}\n`)
    try {
      const state = context({ log: () => {} }).state
      mkdirSync(state, { recursive: true, mode: 0o700 })
      writeFileSync(join(state, 'setup-failure.log'), `${new Date().toISOString()}\n${mode}\n${said}\n`, { mode: 0o600 })
    } catch {}
    return 1
  }
}
