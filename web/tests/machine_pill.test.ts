import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { readFileSync } from 'node:fs'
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
  import {FrameStack, MachinePanel, PillFallback, money, pillFigure, pillWords, startsItself} from './src/MachinePill.tsx';
  const noop = () => {};
  export {money, pillFigure, pillWords, startsItself};
  export function fallback() {
    return renderToStaticMarkup(React.createElement(PillFallback));
  }
  export function stack(frames, total = frames.length, over = {}) {
    return renderToStaticMarkup(React.createElement(FrameStack, { frames, total, ...over }));
  }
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
  pillWords: (seen: Record<string, unknown> | null, now?: number) => string[]
  money: (usd: unknown) => string
  fallback: () => string
  stack: (frames: Record<string, string>[], total?: number, over?: Record<string, unknown>) => string
  pillFigure: (seen: Record<string, unknown> | null, now?: number) => { big: string, small: string }
  startsItself: (seen: Record<string, unknown> | null, screen: 'setup' | 'studio', startedFor: number) => boolean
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

test('while rendering the pill says the average per image and the pace, never the queue', () => {
  assert.deepEqual(pill.pillWords(seen({ state: 'rendering', per_image: 0.022, per_minute: 1.2, waiting: 5 })), ['RENDERING', '2.2¢ PER IMAGE', '72 IMAGES AN HOUR'])
  assert.deepEqual(pill.pillWords(seen({ state: 'rendering', spent: 0.04 })), ['RENDERING', '4¢ SPENT'], 'no image yet shows the money spent')
  assert.deepEqual(pill.pillWords(seen({ waiting: 3 })), ['MACHINE OFF'])
})

test('a start in the pill is its step, its clock and its money', () => {
  assert.deepEqual(pill.pillWords(seen({ state: 'starting', step: 4, steps: 6, began_at: 1_000, spent: 0.04, step_name: 'Checking the model files' }), 1_112),
    ['MACHINE STARTING 4/6', '1:52', '4¢'])
})

test('an idle machine counts down to its stop in the pill', () => {
  assert.deepEqual(pill.pillWords(seen({ state: 'ready', idle_stop_at: 1_750 }), 1_000), ['MACHINE READY', 'STOPS IN 12:30'])
})

test('money reads in cents under a dollar', () => {
  assert.equal(pill.money(0.022), '2.2¢')
  assert.equal(pill.money(0.004), '0.4¢')
  assert.equal(pill.money(0.4), '40¢')
  assert.equal(pill.money(1.5), '$1.50')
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

test('an idle machine shows its countdown, what it made and both buttons', () => {
  const html = pill.panel(seen({
    state: 'ready', gpu: 'RTX 5090', hourly: 1.19, spent: 0.42, can_stop: true, images: 19, per_image: 0.022,
    idle_stop_at: 1_750, stop_for_good_at: 1_700_050_000,
  }), { now: 1_000 })
  assert.match(html, /Stops in/)
  assert.match(html, />12:30</)
  assert.match(html, />19<\/span> <span[^>]*>images/)
  assert.match(html, />42¢<\/span> <span[^>]*>spent/)
  assert.match(html, />2\.2¢<\/span> <span[^>]*>per image/)
  assert.match(html, /KEEP IT RUNNING/)
  assert.match(html, /STOP THE MACHINE/)
  assert.doesNotMatch(html, /START THE MACHINE/)
})

test('rendering shows the money spent large once, the pace, done and waiting, then per image this session and lifetime', () => {
  const html = pill.panel(seen({
    state: 'rendering', gpu: 'RTX 5090', hourly: 1.39, spent: 0.46, can_stop: true, images: 8, rendering: 1, waiting: 3,
    per_image: 0.031, run_per_image: 0.022, per_minute: 1.2,
  }))
  assert.match(html, />46¢<\/span><span[^>]*>spent this session/)
  assert.equal((html.match(/46¢/g) ?? []).length, 1, 'the money spent shows once')
  assert.match(html, /72 images an hour/)
  assert.match(html, />8<\/span> <span[^>]*>done/)
  assert.match(html, />4<\/span> <span[^>]*>waiting/)
  assert.match(html, /2\.2¢ per image this session · 3\.1¢ lifetime/)
  assert.match(html, /RTX 5090 · \$1\.39 an hour/)
  assert.match(html, /Stops 15 min after the last render/)
  assert.doesNotMatch(html, /A MINUTE|a minute/)
})

test('the pill shows one figure for each state', () => {
  assert.deepEqual(pill.pillFigure(seen()), { big: 'OFF', small: '' })
  assert.deepEqual(pill.pillFigure(seen({ today: 0.23 })), { big: '23¢', small: 'TODAY' })
  assert.deepEqual(pill.pillFigure(seen({ state: 'starting', step: 4, steps: 6, began_at: 1_000 }), 1_192), { big: '4/6', small: '· 3:12' })
  assert.deepEqual(pill.pillFigure(seen({ state: 'rendering', spent: 0.05 })), { big: '5¢', small: '' })
  assert.deepEqual(pill.pillFigure(seen({ state: 'ready', idle_stop_at: 1_760 }), 1_000), { big: '12:40', small: 'LEFT' })
  assert.deepEqual(pill.pillFigure(seen({ state: 'stopping' })), { big: 'STOPPING', small: '' })
  assert.deepEqual(pill.pillFigure(seen({ state: 'trouble' })), { big: 'TROUBLE', small: '' })
})

test('off shows the last run in three figures', () => {
  const html = pill.panel(seen({ last_run: { images: 12, spent: 0.31 }, per_image: 0.026 }))
  assert.match(html, /Last run/)
  assert.match(html, />12<\/span> <span[^>]*>images/)
  assert.match(html, />31¢<\/span> <span[^>]*>spent/)
  assert.match(html, />2\.6¢<\/span> <span[^>]*>per image/)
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
  assert.equal(pill.startsItself(off, 'studio', 0), false, 'arriving in the Studio with an empty queue never starts it')
  assert.equal(pill.startsItself(seen({ can_start: true, waiting: 2 }), 'studio', 0), true, 'queued work starts it')
  assert.equal(pill.startsItself(seen({ can_start: true, waiting: 2 }), 'setup', 0), false, 'never during setup')
  assert.equal(pill.startsItself(seen({ can_start: false, open_setup: true, waiting: 2 }), 'studio', 0), false, 'never when not set up')
  assert.equal(pill.startsItself(seen({ state: 'ready', waiting: 2 }), 'studio', 0), false, 'never when it already runs')
  assert.equal(pill.startsItself(seen({ can_start: true, waiting: 2 }), 'studio', 2), false, 'a failed start is not retried for the same work')
  assert.equal(pill.startsItself(seen({ can_start: true, waiting: 3 }), 'studio', 2), true, 'new work tries again')
  assert.equal(pill.startsItself(null, 'studio', 0), false)
})

test('a start shows its clock, the last start, six blocks, its step by name and the model files as squares', () => {
  const starting = seen({
    state: 'starting', step: 5, steps: 6, step_name: 'Checking the model files', said: 'Checking the 7 model files on the disk.',
    gpu: 'RTX 5090', hourly: 1.19, idle_stop_at: 1_700_000_000, stop_for_good_at: 1_700_050_000,
    began_at: 1_000, last_start_seconds: 290, files_done: 3, files_total: 7,
  })
  const html = pill.panel(starting, { now: 1_102 })
  assert.match(html, />1:42</)
  assert.match(html, /last start 5 min/)
  assert.match(html, /Checking the model files/)
  assert.doesNotMatch(html, /Checking the 7 model files on the disk/, 'the long step text stays out until the proof step')
  assert.match(html, />3\/7</)
  assert.equal((html.match(/class="machine-block"/g) ?? []).length, 6, 'one block per step')
  assert.equal((html.match(/class="machine-file"/g) ?? []).length, 7, 'one square per model file')
  assert.doesNotMatch(html, /Stops in/, 'no countdown while it is still starting')
})

test('at the proof step the start says why it renders test frames', () => {
  const html = pill.panel(seen({ state: 'starting', step: 6, steps: 6, step_name: 'Rendering a frame to prove it works', said: 'First start on this disk: test frame 1 of 3.' }))
  assert.match(html, /First start on this disk: test frame 1 of 3\./)
})

test('the latest frame sits on top with two behind it, a count, and links to where it lives', () => {
  const frames = [
    { file: '/api/studio/media/renders/a.jpg', place: 'Armory', name: 'Veyra', href: '#/rpg/cards/c1?look=o1' },
    { file: '/api/studio/media/renders/b.jpg', place: 'Scene', name: 'The Gate', href: '#/rpg/scenes/s1?view=i1' },
    { file: '/api/studio/media/renders/c.jpg', place: 'Heroes', name: 'Veyra', href: '#/rpg/cards/c1' },
  ]
  const html = pill.stack(frames, 10)
  assert.match(html, /href="#\/rpg\/cards\/c1\?look=o1"/)
  assert.match(html, /aria-label="Armory · Veyra"/)
  assert.match(html, />\+9</)
  assert.equal((html.match(/<img /g) ?? []).length, 3)
  assert.doesNotMatch(html, />NEW</)
  assert.match(pill.stack(frames, 10, { fresh: true }), />NEW</)
  assert.match(pill.stack(frames, 3, { dim: true }), /machine-dim/)
  assert.equal(pill.stack([], 0), '', 'no frames yet, no card')
})

test('a price the server does not know never breaks the panel', () => {
  const foreign = pill.panel(seen({ foreign: [{ id: 'pod_2', name: 'castden-render-other', hourly: null }] }))
  assert.match(foreign, /castden-render-other is running on your account and was not started from this computer\. Its price is unknown\./)
  const quote = pill.panel(seen({ can_start: true, quote: { gpu: 'RTX 5090', hourly: null } }))
  assert.match(quote, /RTX 5090/)
  assert.doesNotMatch(quote, /\$/)
  assert.doesNotThrow(() => pill.panel(seen({ state: 'rendering', gpu: 'RTX 5090', hourly: null, spent: null, per_image: null, can_stop: true })))
  assert.doesNotThrow(() => pill.panel(seen({ disk: { size_gb: null, monthly_usd: null } })))
  assert.equal(pill.money(null), '—')
  assert.equal(pill.money(Number.NaN), '—')
})

test('a crash inside the pill leaves the screen and says reload', () => {
  assert.match(pill.fallback(), /MACHINE STATUS UNAVAILABLE · RELOAD/)
  const source = readFileSync(new URL('../src/MachinePill.tsx', import.meta.url), 'utf8')
  assert.ok(source.includes('return <PillBoundary><LiveMachinePill {...props} /></PillBoundary>'))
  assert.ok(source.includes('static getDerivedStateFromError()'))
})
