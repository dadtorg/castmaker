                                                                                 
  
                                                                         
                                                                             
                                                                          
                                                        
   
import assert from 'node:assert/strict'
import { test, after } from 'node:test'
import { readFile, mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'

const strings = JSON.parse(await readFile(new URL('../../packages/locales/en.json', import.meta.url), 'utf8')) as Record<string, string>
const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castden-settings-render-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))

                                                                             
                                                                             
                                                                          
                                                            
  
                                                                                
                                                                
const seeds: { original: string; replacement: string; once: boolean }[] = [
  { original: 'useState<RenderingStatus | null>(null)',
    replacement: 'useState<RenderingStatus | null>(globalThis.__opsFixture.rendering)', once: true },
  { original: 'useState<PodStatus | null>(null)',
    replacement: 'useState<PodStatus | null>(globalThis.__opsFixture.pod)', once: true },
  { original: 'useState<StalePlatesPlan | null>(null)',
    replacement: 'useState<StalePlatesPlan | null>(globalThis.__opsFixture.stalePlates)', once: true },
  { original: 'useState<BackupManifest[]>([])',
    replacement: 'useState<BackupManifest[]>(globalThis.__opsFixture.backups ?? [])', once: true },
  { original: 'useState<PerformanceReport | null>(null)',
    replacement: 'useState<PerformanceReport | null>(globalThis.__opsFixture.performance)', once: true },
]

const dataSeeds: { original: string; replacement: string; once: boolean }[] = [
  { original: 'useState<DataReport | null>(null)',
    replacement: 'useState<DataReport | null>(globalThis.__opsFixture.report)', once: true },
  { original: 'useState<PerfReport | null>(null)',
    replacement: 'useState<PerfReport | null>(globalThis.__opsFixture.perf ?? null)', once: true },
]

const setupSeeds: { original: string; replacement: string; once: boolean }[] = [
  { original: 'useState<boolean | null>(null)',
    replacement: 'useState<boolean | null>(globalThis.__opsFixture.setupDone ?? null)', once: true },
]

const themeSeeds: { original: string; replacement: string; once: boolean }[] = [
  { original: 'useState<RenderDefaultRow[] | null>(null)',
    replacement: 'useState<RenderDefaultRow[] | null>(globalThis.__opsFixture.stacks)', once: true },
  { original: 'useState<ModerationRow[] | null>(null)',
    replacement: 'useState<ModerationRow[] | null>(globalThis.__opsFixture.moderation)', once: true },
  { original: 'useState<DatasetRow[] | null>(null)',
    replacement: 'useState<DatasetRow[] | null>(globalThis.__opsFixture.tagging ?? [])', once: true },
]

function seeded(source: string, list: { original: string; replacement: string; once: boolean }[]): string {
  for (const { original, replacement, once } of list) {
    const occurrences = source.split(original).length - 1
    assert.ok(occurrences >= 1, `${original} must appear at least once`)
    if (once) assert.equal(occurrences, 1, `${original} must match exactly once`)
    source = source.split(original).join(replacement)
  }
  return source
}

const entry = `
  import React from 'react';
  import {renderToStaticMarkup} from 'react-dom/server';
  import {setStrings, t} from './src/catalog/i18n';
  import {SetupContext, SetupPanel} from './src/catalog/integration';
  import {RenderingPanel, RunpodPanel, PerformancePanel} from './src/catalog/ops-panels';
  import {DataPanel} from './src/catalog/components/DataPanel';
  import {ThemeDefaults} from './src/catalog/components/ThemeDefaults';
  const vocab = {label: 'Fantasy', noun: 'hero', noun_plural: 'heroes', wardrobe_label: 'Armory'};
  const noop = () => {};
  export function render(name, fixture) {
    globalThis.__opsFixture = fixture;
    setStrings(${JSON.stringify(strings)}, 'en');
    let child = null;
    if (name === 'rendering') child = <RenderingPanel/>;
    if (name === 'runpod') child = <RunpodPanel/>;
    if (name === 'data') child = <DataPanel cat="rpg" vocab={vocab}/>;
    if (name === 'themes') child = <ThemeDefaults/>;
    if (name === 'performance') child = <PerformancePanel/>;
    if (name === 'setup') child = <SetupPanel/>;
    return renderToStaticMarkup(<SetupContext.Provider value={noop}>{child}</SetupContext.Provider>);
  }
  export function say(key, vars) {
    setStrings(${JSON.stringify(strings)}, 'en');
    return t(key, vars);
  }
`

await build({
  stdin: { contents: entry, resolveDir: webRoot, loader: 'tsx' },
  bundle: true, platform: 'node', format: 'cjs', outfile: join(bundleRoot, 'settings.cjs'),
  logLevel: 'silent', jsx: 'automatic',
  plugins: [{
    name: 'seed-ops-panel-state', setup(builder) {
      builder.onLoad({ filter: /\/catalog\/ops-panels\.tsx$/ }, async (args) => ({
        contents: seeded(await readFile(args.path, 'utf8'), seeds), loader: 'tsx',
      }))
      builder.onLoad({ filter: /\/catalog\/components\/DataPanel\.tsx$/ }, async (args) => ({
        contents: seeded(await readFile(args.path, 'utf8'), dataSeeds), loader: 'tsx',
      }))
      builder.onLoad({ filter: /\/catalog\/integration\.tsx$/ }, async (args) => ({
        contents: seeded(await readFile(args.path, 'utf8'), setupSeeds), loader: 'tsx',
      }))
      builder.onLoad({ filter: /\/catalog\/components\/ThemeDefaults\.tsx$/ }, async (args) => ({
        contents: seeded(await readFile(args.path, 'utf8'), themeSeeds), loader: 'tsx',
      }))
      builder.onResolve({ filter: /^\.\.?\/store$/ }, () => ({ path: 'store', namespace: 'store-stub' }))
      builder.onLoad({ filter: /.*/, namespace: 'store-stub' }, () => ({
        contents: 'export const useStore = () => globalThis.__opsFixture.store ?? {};', loader: 'js',
      }))
    },
  }],
})

const require = createRequire(import.meta.url)
const settings = require(join(bundleRoot, 'settings.cjs')) as {
  render: (name: string, fixture: Record<string, unknown>) => string
  say: (key: string, vars?: Record<string, string | number>) => string
}

const descriptors = ['window', 'document', 'localStorage', 'sessionStorage', 'fetch'].map(
  (key) => [key, Object.getOwnPropertyDescriptor(globalThis, key)] as const)
const storage = new Map<string, string>()
const stubStorage = {
  getItem: (key: string) => storage.get(key) ?? null,
  setItem: (key: string, value: string) => { storage.set(key, value) },
  removeItem: (key: string) => { storage.delete(key) },
}
Object.defineProperties(globalThis, {
  window: { configurable: true, value: { location: { hash: '', search: '' }, innerWidth: 1280, innerHeight: 900 } },
  document: { configurable: true, value: { documentElement: { lang: 'en', dir: 'ltr' } } },
  localStorage: { configurable: true, value: stubStorage },
  sessionStorage: { configurable: true, value: stubStorage },
  fetch: { configurable: true, value: () => { throw new Error('Rendering the Settings panels must not send requests') } },
})
after(() => {
  for (const [key, descriptor] of descriptors) {
    if (descriptor) Object.defineProperty(globalThis, key, descriptor)
    else Reflect.deleteProperty(globalThis, key)
  }
  Reflect.deleteProperty(globalThis, '__opsFixture')
})

test('Rendering panel shows GPU, queue depth and job counts from a fixture, never fetching', () => {
  const html = settings.render('rendering', {
    rendering: {
      reachable: true, message: 'Connected.',
      gpu: { name: 'RTX 4090', vram_total_bytes: 25769803776, vram_free_bytes: 12884901888 },
      queue: { running: 1, pending: 3 },
      jobs: { writer: { queued: 2 }, render: { running: 1, done: 40 } },
      capabilities: { clear_finished: true },
    },
  })
  assert.match(html, /RTX 4090/)
  assert.doesNotMatch(html, /CANCEL PENDING QUEUE/)
  assert.match(html, /CHECK RECIPES/)
  assert.doesNotMatch(html, /https?:\/\//)
})

test('RunPod panel reports the managed install fields defensively', () => {
  const html = settings.render('runpod', {
    pod: {
      asked: true, pod_id: 'pod1', status: 'RUNNING', gpu: 'RTX A6000', hourly: 0.44,
      volume: { id: 'v1', size_gb: 80, monthly_usd: 5.6 }, idle_release_at: null, deadline_at: 1790000000,
    },
  })
  assert.match(html, /RUNNING/)
  assert.match(html, /\$0\.440\/h/)
  assert.match(html, /80 GB/)
  assert.match(html, /STOP/)
})

test('RunPod panel says plainly when there is no managed install', () => {
  const html = settings.render('runpod', { pod: { asked: false, pod_id: '' } })
  assert.match(html, /no managed RunPod installation yet/i)
})

test('Data tab shows disk use, the removal choices, upkeep, stale plates and backups in the open theme\'s words', () => {
  const report = {
    database: { path: '/x/catalog.db', bytes: 5_000_000, wal_bytes: 200_000, shm_bytes: 0, schema_version: 5, tables: [{ table: 'cards', rows: 7 }] },
    frames: { rows: 40, present: 38, missing_on_this_machine: 2, bytes: 900_000 },
    prune: {
      keep_days: 30, orphan_removable: 3, orphan_bytes: 12000, orphan_starred_kept: 1,
      categories: [
        { id: 'jobs', label: 'Finished job rows', count: 5, detail: 'Finished more than 30 days ago.' },
        { id: 'orphan_renders', label: 'Orphaned render rows', count: 3, detail: 'The subject was archived.' },
      ],
      never_removed: 'No frame is ever deleted here, rated or not.',
    },
    shrink: { rows: 12, bytes: 3_400_000, tables: [], versions_stored: 1 },
  }
  const html = settings.render('data', {
    report,
    stalePlates: { law: '1', total: 4, genres: [{ category: 'rpg', rewritable: 4, cards: 3, outfits: 1, with_renders: 2, held: 0 }] },
    store: { meta: { categories: { rpg: { label: 'Fantasy', page_label: 'HEROES', wardrobe_label: 'ARMORY' } } } },
    backups: [{ name: '20260926T120000Z', created_at: '2026-09-26T12:00:00Z', db_sha256: 'abc', db_bytes: 1000, tables: {}, render_files: 5, render_bytes: 2000 }],
  })
  assert.match(html, /REMOVE FOR GOOD · Fantasy/)
  assert.match(html, /EMPTY THE BIN/)
  assert.match(html, /REMOVE ONE HERO/)
  assert.match(html, /CLEAR THE WHOLE THEME/)
  assert.match(html, /Everything already deleted: heroes, armory and scenes\./)
  assert.match(html, /5 finished jobs are older than 30 days/)
  assert.match(html, /3 frame rows point at something that no longer exists/)
  assert.match(html, /12 records each carry a full copy of their theme settings/)
  assert.match(html, /2 frames are recorded but not on this machine/)
  assert.match(html, /Prompts written under older rules/)
  assert.match(html, /4 prompts · HEROES 3 · ARMORY 1/)
  assert.match(html, /REWRITE 4 PROMPTS/)
  assert.match(html, /20260926T120000Z/)
  assert.doesNotMatch(html, /video/i)
  assert.doesNotMatch(html, /https?:\/\//)
})

test('Prompts written under older rules: plain words, never the rules digest, one line a theme', () => {
  const law = '7d3f0c9a41b2e6f8'
  const html = settings.render('data', {
    report: {
      database: { path: '/x/catalog.db', bytes: 1, wal_bytes: 0, shm_bytes: 0, schema_version: 5, tables: [] },
      frames: { rows: 0, present: 0, missing_on_this_machine: 0, bytes: 0 },
      prune: { keep_days: 30, orphan_removable: 0, orphan_bytes: 0, orphan_starred_kept: 0, categories: [], never_removed: '' },
      shrink: { rows: 0, bytes: 0, tables: [], versions_stored: 1 },
    },
    stalePlates: { law, total: 44, genres: [
      { category: 'rpg', rewritable: 43, cards: 12, outfits: 31, with_renders: 20, held: 0 },
      { category: 'mystery', rewritable: 1, cards: 1, outfits: 0, with_renders: 0, held: 2 },
    ] },
    store: { meta: { categories: {
      rpg: { label: 'Fantasy', page_label: 'HEROES', wardrobe_label: 'ARMORY' },
      mystery: { label: 'Mystery', page_label: 'CASES', wardrobe_label: 'KIT' },
    } } },
  })
  assert.doesNotMatch(html, new RegExp(law))
  assert.doesNotMatch(html, /\blaw\b|stale plates/i)
  assert.match(html, /Prompts written under older rules/)
  assert.match(html, /Rewriting uses the writer only: no GPU, no new frames\. Your images stay as they are\./)
  assert.match(html, /Fantasy.*43 prompts · HEROES 12 · ARMORY 31.*REWRITE 43 PROMPTS/s)
  assert.match(html, /Mystery.*1 prompt · CASES 1 · KIT 0 · 2 held for age verification.*REWRITE 1 PROMPT</s)
  assert.equal(settings.say('ops.data.rewrite_queued', { n: 43 }), 'Queued 43 rewrites. They run behind anything you ask for.')
  assert.equal(settings.say('ops.data.rewrite_queued', { n: 1 }), 'Queued 1 rewrite. It runs behind anything you ask for.')
})

test('Settings says CONNECTIONS once setup is done, and OPEN SETUP only while a stage is not', () => {
  const done = settings.render('setup', { setupDone: true })
  assert.match(done, />CONNECTIONS</)
  assert.match(done, /Check or change any of them\./)
  assert.doesNotMatch(done, /OPEN SETUP|unfinished/i)
  const open = settings.render('setup', { setupDone: false })
  assert.match(open, />OPEN SETUP</)
  assert.doesNotMatch(open, />CONNECTIONS</)
  const unknown = settings.render('setup', {})
  assert.match(unknown, />OPEN SETUP</)
})

test('Data tab words nothing with a theme noun of its own', async () => {
  const { readFileSync } = await import('node:fs')
  const source = readFileSync(new URL('../src/catalog/components/DataPanel.tsx', import.meta.url), 'utf8')
  assert.doesNotMatch(source, /['"`](hero|heroes|model|models|anomaly|armory|wardrobe)['"`]/i)
})

test('Data tab steps and writer speed are read from the report and worded with the theme', () => {
  const html = settings.render('data', {
    report: {
      database: { path: '/x/catalog.db', bytes: 1, wal_bytes: 0, shm_bytes: 0, schema_version: 5, tables: [] },
      frames: { rows: 0, present: 0, missing_on_this_machine: 0, bytes: 0 },
      prune: { keep_days: 30, orphan_removable: 0, orphan_bytes: 0, orphan_starred_kept: 0, categories: [], never_removed: '' },
    },
    perf: {
      db: { since: 1790000000, statements: 120, p50_ms: 0.4, p95_ms: 3.2, slow: 1, slow_ms: 250,
        shapes: [{ sql: 'SELECT * FROM cards WHERE id = ?', calls: 20, p50_ms: 0.2, p95_ms: 0.9, max_ms: 1.2, total_ms: 4, errors: 0 }],
        origins: [{ origin: 'GET /api/studio/cards', calls: 20, total_ms: 4, p95_ms: 0.9, max_ms: 1.2 }] },
      steps: { hours: 24, category: 'rpg', steps: [
        { kind: 'card_write', lane: 'writer', jobs: 4, done: 3, failed: 1, open: 0, wait_p50_ms: 120, run_p50_ms: 8200, run_p95_ms: 12000, run_max_ms: 13000 },
        { kind: 'location_description', lane: 'writer', jobs: 1, done: 1, failed: 0, open: 0, wait_p50_ms: 10, run_p50_ms: 900, run_p95_ms: 900, run_max_ms: 900 },
      ] },
      writer: { hours: 24, calls: 5, models: [{ provider: 'local', model: 'test-writer', calls: 5, failed: 0, p50_ms: 8000, p95_ms: 12000, max_ms: 13000, prompt_tokens_avg: 900, completion_tokens_avg: 300, cached_share: 0.5 }] },
    },
  })
  assert.match(html, /hero: write/)
  assert.match(html, /location description/)
  assert.match(html, /8\.2 s/)
  assert.match(html, /test-writer/)
  assert.match(html, /GET \/api\/studio\/cards/)
  assert.match(html, /120 database calls since/)
})

test('The defaults grid has one heading per theme, a pull-down where there is a choice and a plain line where there is none', () => {
  const html = settings.render('themes', {
    store: { meta: { categories: { rpg: { label: 'Fantasy' }, second: { label: 'Second' }, third: { label: 'Third' } } }, flash: () => {}, reloadMeta: () => {} },
    stacks: [
      { genre: 'rpg', pack_default: 'plain', chosen: 'fine', choices: ['plain', 'fine'], labels: { fine: 'Fine detail' } },
      { genre: 'second', pack_default: 'plain', chosen: '', choices: [], labels: {} },
    ],
    moderation: [
      { genre: 'rpg', declared: true, modes: ['off', 'code', 'llm'], default_mode: 'code', chosen: 'code', rewrite_model: 'writer-x', explicit: false },
      { genre: 'second', declared: false, modes: [], default_mode: 'off', chosen: 'off', rewrite_model: '', explicit: false },
    ],
    tagging: [{ genre: 'rpg', modes: ['vision', 'brief'], default_mode: 'vision', mode: 'brief' }],
  })
  for (const head of ['DEFAULT STYLE', 'RENDER ENGINE', 'MODERATION', 'DATASET TAGS']) assert.match(html, new RegExp(head))
  assert.doesNotMatch(html, />THEME</)
  for (const theme of ['Fantasy', 'Second', 'Third']) assert.match(html, new RegExp(theme))
  assert.equal(html.split('<select').length - 1, 3)
  assert.match(html, /Fine detail/)
  assert.match(html, /OFF/)
  assert.equal((html.match(/No choice available/g) || []).length, 4)   // style and dataset tags, for Second and Third
  assert.equal((html.match(/No rule available/g) || []).length, 2)
  assert.doesNotMatch(html, /https?:\/\//)
})

test('The defaults grid draws nothing until the themes are known', () => {
  const html = settings.render('themes', { store: { meta: { categories: {} }, flash: () => {}, reloadMeta: () => {} }, stacks: [], moderation: [] })
  assert.equal(html, '')
})

test('Performance panel reports p95 loop lag and call counts from the fixture', () => {
  const html = settings.render('performance', {
    performance: {
      events: 128, since: 0,
      routes: [{ source: 'server', route: '/api/studio/cards', calls: 12, p50_ms: 4.2, p95_ms: 11.5, max_ms: 30, total_ms: 60, errors: 0 }],
      slow: [], errors: [], bursts: [],
      loop_lag: { samples: 40, p95_ms: 3.1, max_ms: 9 },
      thresholds: { slow_ms: 400, burst: [40, 10] },
    },
  })
  assert.match(html, /128/)
  assert.match(html, /3\.1 ms/)
  assert.match(html, /\/api\/studio\/cards/)
})

test('RunPod Stop sends the confirmation word the endpoint requires', async () => {
  const { readFileSync } = await import('node:fs')
  const source = readFileSync(new URL('../src/catalog/ops.ts', import.meta.url), 'utf8')
  assert.match(source, /confirm: 'stop_pod'/)
})

test('RunPod panel offers no Stop when nothing is rented', () => {
  const html = settings.render('runpod', { pod: { asked: true, pod_id: '', released: true, released_said: 'The rented machine was released.', volume: { size_gb: 50, monthly_usd: 3.5 } } })
  assert.match(html, /released/)
  assert.doesNotMatch(html, />STOP</)
})

test('RunPod Stop refreshes from the status endpoint instead of trusting the stop response', async () => {
  const { readFileSync } = await import('node:fs')
  const source = readFileSync(new URL('../src/catalog/ops-panels.tsx', import.meta.url), 'utf8')
  const stopBlock = source.slice(source.indexOf('stopPod().then'), source.indexOf('stopPod().then') + 400)
  assert.match(stopBlock, /load\(\)/)
  assert.doesNotMatch(stopBlock, /setPod\(/)
})

const shapes = {
  none: { asked: false, pod_id: '', status: '', gpu: '', hourly: 0.0, address: '', anomaly: '', watching: false },
  running: { asked: true, pod_id: 'abc123', status: 'RUNNING', gpu: 'NVIDIA RTX A6000', hourly: 0.49, address: 'https://abc123-8188.proxy.runpod.net', anomaly: '', watching: true, stopping: false,
    released: false, released_said: '', released_pod_id: '', keep_alive: true, idle_release_at: 1790000900.0, deadline_at: 1790007200.0,
    volume: { id: 'vol123', size_gb: 50, data_center: 'EU-RO-1', monthly_usd: 3.5 }, foreign: [] },
  released: { asked: true, pod_id: '', status: '', gpu: '', hourly: 0.0, address: '', anomaly: '', watching: false, stopping: false, keep_alive: false,
    released: true, released_pod_id: 'abc123', released_said: 'The rented machine was released. Rent it again from setup.',
    idle_release_at: null, deadline_at: null, volume: { id: 'vol123', size_gb: 50, data_center: 'EU-RO-1', monthly_usd: 3.5 }, foreign: [] },
  anomaly: { asked: false, pod_id: '', status: '', gpu: '', hourly: 0.0, address: '', anomaly: 'The saved key belongs to another account.', watching: false,
    released: false, released_said: '', released_pod_id: '', keep_alive: false, idle_release_at: null, deadline_at: null, volume: null, foreign: [] },
}

test('RunPod panel on the real response shapes', () => {
  assert.match(settings.render('runpod', { pod: shapes.none }), /no managed RunPod installation yet/i)
  const running = settings.render('runpod', { pod: shapes.running })
  assert.match(running, /RUNNING/)
  assert.match(running, /\$0\.490\/h/)
  assert.match(running, /50 GB/)
  assert.match(running, /\$3\.50\/mo/)
  assert.match(running, />STOP</)
  const released = settings.render('runpod', { pod: shapes.released })
  assert.match(released, /released/)
  assert.match(released, /50 GB/)
  assert.doesNotMatch(released, />STOP</)
  assert.match(settings.render('runpod', { pod: shapes.anomaly }), /another account/)
  const foreign = settings.render('runpod', { pod: { ...shapes.running, foreign: [{ id: 'zzz999', name: 'castden-x', hourly: 0.49 }] } })
  assert.match(foreign, /zzz999/)
})
