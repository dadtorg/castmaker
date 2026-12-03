import { spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, statfsSync, writeFileSync } from 'node:fs'
import { arch, homedir, hostname, platform, release, tmpdir } from 'node:os'
import { join } from 'node:path'

import { context, fingerprints, healthAt } from './lib/bootstrap.mjs'
import { findNpm, ROOT } from './lib/toolchain.mjs'

const REPORTS = join(ROOT, 'Debug')

function readJson(path) {
  try { return JSON.parse(readFileSync(path, 'utf8')) } catch { return null }
}

function run(command, args, options = {}) {
  const done = spawnSync(command, args, { cwd: ROOT, encoding: 'utf8', timeout: 120000, windowsHide: true, ...options })
  return done.error ? { ok: false, out: '', err: String(done.error.message || done.error) } : { ok: done.status === 0, out: done.stdout || '', err: done.stderr || '' }
}

function redact(text) {
  let out = String(text)
  const home = homedir()
  if (home && home !== '/') out = out.split(home).join('~')
  const host = hostname().split('.')[0]
  if (host && host.length > 2 && host.toLowerCase() !== 'localhost') out = out.replace(new RegExp(host.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi'), '<this computer>')
  return out
    .replace(/\b(?:rpa|hf)_[A-Za-z0-9_]{8,}/g, '<redacted>')
    .replace(/\bsk-[A-Za-z0-9_-]{16,}/g, 'sk-<redacted>')
    .replace(/\bBearer\s+\S+/gi, 'Bearer <redacted>')
    .replace(/\b[0-9a-f]{32,}\b/g, '<redacted>')
}

function npmVersion() {
  try {
    const got = run(findNpm(), ['--version'], { shell: platform() === 'win32' })
    return got.ok ? got.out.trim() : ''
  } catch { return '' }
}

function git() {
  if (!existsSync(join(ROOT, '.git'))) return { commit: '', changed: 'not a git checkout' }
  const commit = run('git', ['rev-parse', '--short', 'HEAD'])
  const status = run('git', ['status', '--porcelain'])
  return { commit: commit.ok ? commit.out.trim() : '', changed: status.ok ? status.out.split('\n').filter(Boolean).length : '?' }
}

function setupState(ctx) {
  const installed = readJson(ctx.manifest)
  if (!installed || !installed.python) return { state: 'never ran', python: '' }
  const wanted = fingerprints(ROOT)
  const current = installed.pythonFingerprint === wanted.python && installed.webFingerprint === wanted.web && installed.buildFingerprint === wanted.build
  return { state: current ? 'ready' : 'out of date', python: existsSync(installed.python) ? installed.python : '' }
}

async function running(ctx) {
  const service = readJson(ctx.service)
  if (!service || !service.port) return ''
  const url = `http://127.0.0.1:${service.port}`
  try { return (await healthAt(url, service.instanceId)) ? url : '' } catch { return '' }
}

function diskFree() {
  try { const s = statfsSync(ROOT); return Math.floor((s.bavail * s.bsize) / 1024 ** 3) } catch { return null }
}

function reportPath() {
  const now = new Date()
  const two = (number) => String(number).padStart(2, '0')
  const stamp = `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())}-${two(now.getHours())}-${two(now.getMinutes())}-${two(now.getSeconds())}`
  return join(REPORTS, `castmaker-report-${stamp}.md`)
}

function save(text) {
  try {
    const path = reportPath()
    mkdirSync(REPORTS, { recursive: true })
    writeFileSync(path, text)
    return { path, why: '' }
  } catch (error) {
    return { path: '', why: String(error.message || error) }
  }
}

function copy(text) {
  const tool = platform() === 'darwin' ? ['pbcopy', []] : platform() === 'win32' ? ['clip', []] : ['xclip', ['-selection', 'clipboard']]
  const done = spawnSync(tool[0], tool[1], { input: text, windowsHide: true })
  return !done.error && done.status === 0
}

function fallback(node, reason) {
  const lines = ['### Castmaker diagnostic report', '', '**What looks wrong**', '']
  const major = Number(node.node.split('.')[0])
  if (major < 20) lines.push(`- Node.js ${node.node} is too old. Install Node.js 22 from https://nodejs.org/en/download, then run npm run setup.`)
  if (node.setup !== 'ready') lines.push('- Setup has not finished in this folder. Run npm run setup.')
  lines.push(`- The Python part of this report could not run: ${reason}`, '', '| Check | Result |', '| --- | --- |')
  for (const [name, value] of Object.entries(node)) lines.push(`| ${name} | ${value === '' || value === null ? 'none' : value} |`)
  try {
    const saved = readFileSync(join(context({ log: () => {} }).state, 'server.log'), 'utf8').split('\n').slice(-40).join('\n').trim()
    if (saved) lines.push('', '**Server output (last lines)**', '', '```text', saved, '```')
  } catch {}
  return lines.join('\n') + '\n'
}

function lastFailure(ctx) {
  try { return readFileSync(join(ctx.state, 'setup-failure.log'), 'utf8').trim().replace(/\s*\n\s*/g, ' / ').slice(0, 1200) } catch { return '' }
}
const ctx = context({ log: () => {} })
const setup = setupState(ctx)
const repo = git()
const node = {
  castmaker: readJson(join(ROOT, 'package.json'))?.version ?? '?',
  commit: repo.commit,
  changed_files: repo.changed,
  node: process.versions.node,
  npm: npmVersion(),
  os: `${platform()} ${release()} ${arch()}`,
  setup: setup.state,
  env_file: existsSync(join(ROOT, '.env')),
  last_setup_failure: lastFailure(ctx),
  running: await running(ctx),
  disk_free_gb: diskFree(),
}

let text
if (setup.python) {
  const folder = mkdtempSync(join(tmpdir(), 'castmaker-doctor-'))
  const facts = join(folder, 'node.json')
  writeFileSync(facts, JSON.stringify(node))
  const done = run(setup.python, ['-m', 'server.doctor', '--node', facts], { env: { ...ctx.env, CASTDEN_SERVER_LOG: join(ctx.state, 'server.log') } })
  rmSync(folder, { recursive: true, force: true })
  text = done.ok && done.out.trim() ? done.out : fallback(node, (done.err.trim().split('\n').pop() || 'no output').slice(0, 300))
} else {
  text = fallback(node, 'setup has not prepared Python in this folder yet')
}
text = redact(text)
process.stdout.write(text)
const saved = save(text)
const copied = copy(text)
process.stdout.write(`\nPaste the report into a new GitHub issue to ask for help.${copied ? ' It is already on your clipboard.' : ''} Keys, tokens, your home folder and this computer's name are removed.\n`)
process.stdout.write(saved.path ? `\nYour report is saved here:\n\n  ${saved.path}\n` : `\nThe report could not be saved, so copy it from this window. ${saved.why}\n`)
