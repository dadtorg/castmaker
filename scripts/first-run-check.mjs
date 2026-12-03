import { spawn, spawnSync } from 'node:child_process'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'
import process from 'node:process'
import { context, healthAt } from './lib/bootstrap.mjs'
import { ROOT } from './lib/toolchain.mjs'

const windows = process.platform === 'win32'
const npm = windows ? 'npm.cmd' : 'npm'
const ctx = context({ log: () => {} })
const sleep = (ms) => new Promise((accept) => setTimeout(accept, ms))

function fail(said) {
  console.error(`\nFirst-run check failed: ${said}`)
  for (const name of ['setup-failure.log', 'server.log']) {
    const path = join(ctx.state, name)
    if (existsSync(path)) console.error(`\n--- ${name}\n${readFileSync(path, 'utf8').split('\n').slice(-60).join('\n')}`)
  }
  process.exitCode = 1
}

function readJson(path) {
  try { return JSON.parse(readFileSync(path, 'utf8')) } catch { return null }
}

function seedOldFailure(python) {
  const source = [
    'from farm.runpod import jobs',
    "jobs._jobs['provision'] = jobs.Job(kind='provision', state=jobs.FAILED, step='An old step', steps_done=4, steps_total=12, started=0.0, finished=12.0, error='A failure from an earlier server process.')",
    'jobs._save()',
  ].join('\n')
  return spawnSync(python, ['-c', source], { cwd: ROOT, env: ctx.env, encoding: 'utf8', windowsHide: true })
}

async function waitForServer(child) {
  for (let attempt = 0; attempt < 240; attempt += 1) {
    if (child.exitCode !== null) return ''
    const service = readJson(ctx.service)
    if (service?.port && service?.instanceId) {
      const url = `http://127.0.0.1:${service.port}`
      if (await healthAt(url, service.instanceId)) return url
    }
    await sleep(500)
  }
  return ''
}

function stop(child) {
  if (child.exitCode !== null) return
  if (windows) spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F'], { windowsHide: true })
  else {
    try { process.kill(-child.pid, 'SIGTERM') } catch {}
  }
}

const json = { 'Content-Type': 'application/json' }

async function check(url) {
  const pod = await fetch(`${url}/api/setup/pod`)
  if (!pod.ok) return `/api/setup/pod answered ${pod.status} on a fresh computer`
  const job = await (await fetch(`${url}/api/setup/job/provision`)).json()
  if (job.earlier !== true || job.outdated !== true) return 'a failure saved by an earlier version would reach the first screen'
  if (job.error !== 'A failure from an earlier server process.') return 'the saved reason was lost'
  const report = (await (await fetch(`${url}/api/setup/report`)).json()).text
  if (!report.includes('in an earlier server process')) return 'the report does not say which server process failed'
  if (!report.includes('WHAT THE SERVER PRINTED LAST') || !report.includes('starting on')) return 'the report does not carry the server output'
  const studio = await fetch(`${url}/api/setup/studio`, { method: 'POST', headers: json, body: '{}' })
  if (!studio.ok) return `opening Studio answered ${studio.status}`
  const hero = await fetch(`${url}/api/studio/cards`, { method: 'POST', headers: json, body: JSON.stringify({ category: 'rpg', attributes: {}, name: '', age: 30, brief: 'male paladin' }) })
  if (!hero.ok) return `creating a hero answered ${hero.status}`
  const made = await hero.json()
  const refused = await fetch(`${url}/api/studio/cards/${made.id}/produce`, { method: 'POST', headers: json, body: JSON.stringify({ mode: 'fill_empty', and_render: true }) })
  const said = await refused.json()
  if (refused.status !== 409 || !said.error?.message?.includes('Reconnect in setup')) return `with no writer, a new hero answered ${refused.status}: ${JSON.stringify(said)}`
  const after = (await (await fetch(`${url}/api/setup/report`)).json()).text
  if (!after.includes('[castmaker] 409 POST')) return 'a refused request did not reach the report'
  const doctor = spawnSync(process.execPath, [join(ROOT, 'scripts', 'doctor.mjs')], { cwd: ROOT, env: process.env, encoding: 'utf8', windowsHide: true, timeout: 180000 })
  if (doctor.status !== 0) return `npm run doctor ended with ${doctor.status}: ${doctor.stderr}`
  const path = doctor.stdout.trimEnd().split('\n').pop().trim()
  if (dirname(path) !== join(ROOT, 'Debug') || !basename(path).startsWith('castmaker-report-')) return `Doctor did not end by naming its report: ${path}`
  const written = readFileSync(path, 'utf8')
  if (!written.includes('[castmaker] 409 POST')) return 'Doctor did not report the refused request'
  if (!written.includes('recent request')) return 'Doctor did not name the refused request at the top'
  return ''
}

const setup = spawnSync(npm, ['run', 'setup', '--', '--prepare-only', '--no-open'], { cwd: ROOT, stdio: 'inherit', shell: windows })
if (setup.status !== 0) {
  fail(`npm run setup ended with ${setup.status}`)
} else {
  const python = readJson(ctx.manifest)?.python
  const seeded = python ? seedOldFailure(python) : { status: 1, stderr: 'setup recorded no Python' }
  if (seeded.status !== 0) {
    fail(`the saved failure could not be written: ${seeded.stderr}`)
  } else {
    writeFileSync(ctx.manifest, JSON.stringify({ ...readJson(ctx.manifest), buildFingerprint: 'an older version' }))
    const child = spawn(npm, ['start', '--', '--no-open'], { cwd: ROOT, stdio: 'inherit', shell: windows, detached: !windows })
    const url = await waitForServer(child)
    const problem = url ? await check(url).catch((error) => String(error)) : 'the server never answered /api/health'
    stop(child)
    await sleep(1500)
    if (problem) fail(problem)
    else {
      writeFileSync(join(ctx.state, 'first-run-check.txt'), `passed on ${process.platform}\n`)
      console.log(`\nFirst-run check passed on ${process.platform} at ${url}.`)
    }
  }
}
