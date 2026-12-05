import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'

const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castmaker-machine-pill-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))

const entry = `
  import React from 'react';
  import {renderToStaticMarkup} from 'react-dom/server';
  import {MachinePanel, pillWords, startsItself} from './src/MachinePill.tsx';
  const noop = () => {};
  export {pillWords, startsItself};
  export function panel(seen, over = {}) {
    return renderToStaticMarkup(React.createElement(MachinePanel, {
      seen, screen: 'studio', busy: '', note: '', asking: false, reportWord: 'COPY REPORT',
      onStart: noop, onStop: noop, onConfirmStop: noop, onCancelStop: noop, onKeep: noop, onSetup: noop, onCopy: noop, ...over,
    }));
  }
`
await build({
  stdin: { contents: entry, resolveDir: webRoot, loader: 'tsx' },
  bundle: true, platform: 'node', format: 'cjs', outfile: join(bundleRoot, 'pill.cjs'),
  logLevel: 'silent', jsx: 'automatic',
})
const require = createRequire(import.meta.url)
const pill = require(join(bundleRoot, 'pill.cjs')) as {
  pillWords: (seen: Record<string, unknown> | null, celebrate?: boolean) => string[]
  startsItself: (seen: Record<string, unknown> | null, screen: 'setup' | 'studio', arrived: boolean, startedFor: number) => boolean
  panel: (seen: Record<string, unknown> | null, over?: Record<string, unknown>) => string
}

function seen(over: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    state: 'off', said: '', step: 0, steps: 0, gpu: '', hourly: 0, spent: null, idle_stop_at: null, stop_for_good_at: null,
    keep_soon: false, can_start: false, open_setup: false, can_stop: false, setup_running: false, disk: null, foreign: [],
    writing: 0, rendering: 0, waiting: 0, per_minute: 0, ...over,
  }
}

test('the pill says one state in plain words', () => {
  assert.deepEqual(pill.pillWords(seen()), ['MACHINE OFF'])
  assert.deepEqual(pill.pillWords(seen({ state: 'starting', step: 3, steps: 6 })), ['MACHINE STARTING 3/6'])
  assert.deepEqual(pill.pillWords(seen({ state: 'starting' })), ['MACHINE STARTING'])
  assert.deepEqual(pill.pillWords(seen({ state: 'ready' })), ['MACHINE READY'])
  assert.deepEqual(pill.pillWords(seen({ state: 'stopping' })), ['MACHINE STOPPING'])
  assert.deepEqual(pill.pillWords(seen({ state: 'trouble' })), ['MACHINE NEEDS YOU'])
  assert.deepEqual(pill.pillWords(null), ['MACHINE'])
})

test('the pill carries the rate while rendering and the queue whenever work waits', () => {
  assert.deepEqual(pill.pillWords(seen({ state: 'rendering', per_minute: 12, waiting: 5 })), ['RENDERING', '12 A MINUTE', '5 WAITING'])
  assert.deepEqual(pill.pillWords(seen({ state: 'rendering', per_minute: 1.5 })), ['RENDERING', '1.5 A MINUTE'])
  assert.deepEqual(pill.pillWords(seen({ state: 'rendering' })), ['RENDERING'], 'no finished frame yet means no rate')
  assert.deepEqual(pill.pillWords(seen({ waiting: 3 })), ['MACHINE OFF', '3 WAITING'])
})

test('off offers one way forward and no stop', () => {
  const html = pill.panel(seen({ can_start: true, quote: { gpu: 'RTX 5090', hourly: 1.19 } }))
  assert.match(html, /START THE MACHINE/)
  assert.match(html, /RTX 5090 · \$1\.19 an hour/)
  assert.doesNotMatch(html, /STOP THE MACHINE/)
  assert.doesNotMatch(html, /released/i)
})

test('with no GPU free it says the start waits', () => {
  assert.match(pill.panel(seen({ can_start: true, quote: { gpu: '', hourly: 0 } })), /No GPU is free right now/)
})

test('a person who never set up gets setup and no start', () => {
  const html = pill.panel(seen({ open_setup: true }))
  assert.match(html, /OPEN SETUP/)
  assert.doesNotMatch(html, /START THE MACHINE/)
})

test('a machine that is up shows what it costs and only a stop', () => {
  const html = pill.panel(seen({
    state: 'ready', gpu: 'RTX 5090', hourly: 1.19, spent: 0.42, can_stop: true,
    idle_stop_at: 1_700_000_000, stop_for_good_at: 1_700_050_000,
  }))
  assert.match(html, /RTX 5090 · \$1\.19 an hour/)
  assert.match(html, /\$0\.42 so far/)
  assert.match(html, /Stops itself at .* if nobody uses it/)
  assert.match(html, /Stops for good at/)
  assert.match(html, /STOP THE MACHINE/)
  assert.doesNotMatch(html, /START THE MACHINE/)
  assert.doesNotMatch(html, /KEEP IT RUNNING/)
})

test('keep it running appears only when the idle stop is close', () => {
  assert.match(pill.panel(seen({ state: 'ready', can_stop: true, keep_soon: true })), /KEEP IT RUNNING/)
})

test('the numbers are always there to read', () => {
  const html = pill.panel(seen({ state: 'rendering', per_minute: 12, rendering: 2, waiting: 5, writing: 1 }))
  for (const label of ['Frames a minute', 'Rendering', 'Waiting', 'Writing']) assert.match(html, new RegExp(label))
  assert.match(pill.panel(seen()), /—/, 'no frame finished yet shows a dash')
})

test('a retained disk is shown with its price and its console link', () => {
  const html = pill.panel(seen({ disk: { size_gb: 50, monthly_usd: 3.5 } }))
  assert.match(html, /50 GB/)
  assert.match(html, /\$3\.50/)
  assert.match(html, /console\.runpod\.io\/user\/storage/)
})

test('a disk with no size yet draws without a price', () => {
  const html = pill.panel(seen({ disk: { size_gb: null, monthly_usd: null } }))
  assert.match(html, /Disk being created/)
  assert.doesNotMatch(html, /a month/)
})

test('a machine started elsewhere on the account is named with its cost', () => {
  const html = pill.panel(seen({ foreign: [{ id: 'pod_2', name: 'castden-render-other', hourly: 0.42 }] }))
  assert.match(html, /castden-render-other/)
  assert.match(html, /\$0\.42\/hour/)
  assert.match(html, /was not started from this computer/)
})

test('trouble says the reason and a refused start offers setup', () => {
  const html = pill.panel(seen({ state: 'trouble', said: 'RunPod refused.', can_start: true }), { note: 'Confirm the disk first.' })
  assert.match(html, /RunPod refused\./)
  assert.match(html, /Confirm the disk first\./)
  assert.match(html, /OPEN SETUP/)
})

test('stopping a running setup asks first', () => {
  const html = pill.panel(seen({ state: 'starting', can_stop: true, setup_running: true }), { asking: true })
  assert.match(html, /This ends the setup that is running/)
  assert.match(html, /STOP THE SETUP/)
  assert.match(html, /KEEP GOING/)
  assert.doesNotMatch(html, /STOP THE MACHINE/)
})

test('report and help are always there, even with no answer yet', () => {
  const html = pill.panel(null)
  assert.match(html, /COPY REPORT/)
  assert.match(html, /HELP/)
  assert.match(html, /\/docs\/user-guide\//)
})

test('a running machine shows its hourly price in the pill', () => {
  assert.deepEqual(pill.pillWords(seen({ state: 'starting', hourly: 0.59 })), ['MACHINE STARTING', '$0.59 AN HOUR'])
  assert.deepEqual(pill.pillWords(seen({ state: 'ready', hourly: 1.19 })), ['MACHINE READY', '$1.19 AN HOUR'])
  assert.deepEqual(pill.pillWords(seen({ state: 'off', hourly: 0 })), ['MACHINE OFF'])
})

test('on the setup screen the panel shows status and never offers start or setup', () => {
  const startable = pill.panel(seen({ can_start: true, waiting: 4, quote: { gpu: 'RTX 5090', hourly: 1.19 } }), { screen: 'setup' })
  assert.doesNotMatch(startable, /START THE MACHINE/)
  assert.doesNotMatch(startable, /OPEN SETUP/)
  assert.match(startable, /MACHINE OFF/)
  assert.doesNotMatch(pill.panel(seen({ open_setup: true }), { screen: 'setup' }), /OPEN SETUP/)
  assert.doesNotMatch(pill.panel(seen({ state: 'trouble', said: 'RunPod refused.' }), { screen: 'setup', note: 'Confirm the disk first.' }), /OPEN SETUP/)
  assert.match(pill.panel(seen({ state: 'ready', can_stop: true }), { screen: 'setup' }), /STOP THE MACHINE/)
})

test('the machine starts by itself only on the Studio', () => {
  const off = seen({ can_start: true })
  assert.equal(pill.startsItself(off, 'studio', true, 0), true, 'arriving from a finished setup starts it')
  assert.equal(pill.startsItself(off, 'studio', false, 0), false, 'opening the Studio with nothing queued does not')
  assert.equal(pill.startsItself(seen({ can_start: true, waiting: 2 }), 'studio', false, 0), true, 'queued work starts it')
  assert.equal(pill.startsItself(seen({ can_start: true, waiting: 2 }), 'setup', true, 0), false, 'never during setup')
  assert.equal(pill.startsItself(seen({ can_start: false, open_setup: true, waiting: 2 }), 'studio', true, 0), false, 'never when not set up')
  assert.equal(pill.startsItself(seen({ state: 'ready', waiting: 2 }), 'studio', false, 0), false, 'never when it already runs')
  assert.equal(pill.startsItself(seen({ can_start: true, waiting: 2 }), 'studio', false, 2), false, 'a failed start is not retried for the same work')
  assert.equal(pill.startsItself(seen({ can_start: true, waiting: 3 }), 'studio', false, 2), true, 'new work tries again')
  assert.equal(pill.startsItself(null, 'studio', true, 0), false)
})

test('a start shows its step by name, a running clock, the usual time and the model files as squares', () => {
  const starting = seen({
    state: 'starting', step: 5, steps: 6, step_name: 'Checking the model files', said: 'Checking the 7 model files on the disk.',
    gpu: 'RTX 5090', hourly: 1.19, idle_stop_at: 1_700_000_000, stop_for_good_at: 1_700_050_000,
    began_at: 1_000, estimate_seconds: 170, files_done: 3, files_total: 7,
  })
  assert.deepEqual(pill.pillWords(starting).slice(0, 2), ['MACHINE STARTING 5/6', 'Checking the model files'])
  const html = pill.panel(starting, { now: 1_102 })
  assert.match(html, />1:42</)
  assert.match(html, /A start usually takes about 3 min/)
  assert.match(html, /3 of 7 model files checked/)
  assert.equal((html.match(/border-radius:2px/g) ?? []).length, 7, 'one square per model file')
  assert.doesNotMatch(html, /Stops itself at/, 'no stop time while it is still starting')
  assert.doesNotMatch(html, /Stops for good at/)
})

test('the first frame after a start is celebrated in one line', () => {
  const ready = seen({ state: 'rendering', can_stop: true })
  assert.ok(pill.pillWords(ready, true).includes('It works. Your first frame is here.'))
  assert.ok(!pill.pillWords(ready, false).includes('It works. Your first frame is here.'))
  assert.match(pill.panel(ready, { celebrate: true }), /It works\. Your first frame is here\./)
})
