import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { readFile, mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'
import type { Card, GalleryGroup, Meta, Scene, SceneImageFull } from '../src/catalog/types'

                                                                               
                                                                                
const fixture = JSON.parse(await readFile(new URL('./fixtures/catalog-data.json', import.meta.url), 'utf8')) as {
  meta: Omit<Meta, 'strings'>; cards: Card[]; scenes: Scene[];
  gallery: GalleryGroup[]; images: SceneImageFull[];
}
const strings = JSON.parse(await readFile(new URL('../../packages/locales/en.json', import.meta.url), 'utf8')) as Record<string, string>
const meta = { ...fixture.meta, strings } as Meta
const settings = JSON.parse(await readFile(new URL('./fixtures/catalog-settings.json', import.meta.url), 'utf8')) as Record<string, unknown>
const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castden-catalog-render-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))

                                                                                
                                                                             
const seeds: Record<string, [string, string]> = {
  CardView: ['useState<Card | null>(null)', 'useState<Card | null>(globalThis.__catalogFixture.card ?? null)'],
  OutfitDrawer: ['useState<Card | null>(null)', 'useState<Card | null>(globalThis.__catalogFixture.card ?? null)'],
  ImageDrawer: ['useState<SceneImageFull | null>(null)', 'useState<SceneImageFull | null>(globalThis.__catalogFixture.image ?? null)'],
  sceneWindow: ['useState<WindowState>({ items: [], total: 0, loaded: false, error: null })', 'useState<WindowState>(globalThis.__catalogFixture.sceneWindow)'],
  SettingsPage: ['useState<any>(null)', 'useState<any>(globalThis.__catalogFixture.recent ?? null)'],
  JobDock: ['const [open, setOpen] = useState(false)', 'const [open, setOpen] = useState(globalThis.__catalogFixture.jobsOpen ?? false)'],
}
const promptSeeds: [string, string][] = [
  ['useState<PromptRow[]>([])', 'useState<PromptRow[]>(globalThis.__catalogFixture.prompts.prompts)'],
  ['useState<GroupRow[]>([])', 'useState<GroupRow[]>(globalThis.__catalogFixture.prompts.groups)'],
  ['useState({ total_chars: 0, total_compiled_chars: 0, edited_count: 0 })', 'useState(globalThis.__catalogFixture.prompts)'],
  ['const [open, setOpen] = useState<string | null>(null)', 'const [open, setOpen] = useState<string | null>("card_prompt")'],
  ['useState<PromptDetail | null>(null)', 'useState<PromptDetail | null>(globalThis.__catalogFixture.detail)'],
  ["useState('')", 'useState(globalThis.__catalogFixture.detail.body)'],
  ["useState<'edit' | 'laws' | 'resolved' | 'sample' | 'history'>('edit')", "useState<'edit' | 'laws' | 'resolved' | 'sample' | 'history'>(globalThis.__catalogFixture.promptTab ?? 'edit')"],
]
const entry = `
  import React from 'react';
  import {renderToStaticMarkup} from 'react-dom/server';
  import App from './src/catalog/App';
  import {FixtureContext, StoreProvider, useStore} from './src/catalog/store';
  import {SetupContext} from './src/catalog/integration';
  import {setStrings} from './src/catalog/i18n';
  import {NewCardDialog} from './src/catalog/components/NewCardDialog';
  import {AddShotDialog} from './src/catalog/components/AddShotDialog';
  import {CreateFromDialog} from './src/catalog/components/CreateFromDialog';
  import {RemixDialog} from './src/catalog/components/RemixDialog';
  import {Lightbox} from './src/catalog/components/plate';
  const noop = () => {};
  function Probe() {
    const {cat, page, vocab} = useStore();
    return <output>{JSON.stringify({cat,page,label:vocab?.label})}</output>;
  }
  export function boot(meta) {
    return renderToStaticMarkup(<StoreProvider initialMeta={meta}><Probe/></StoreProvider>);
  }
  export function render(name, store, details) {
    globalThis.__catalogFixture = {...details, sceneWindow: {items:store.scenes,total:store.scenes.length,loaded:store.loaded,error:null}};
    setStrings(store.meta?.strings ?? {}, store.locale);
    let child = <App/>;
    if (name === 'new-card') child = <NewCardDialog onClose={noop} onLaunched={noop}/>;
    if (name === 'add-shot') child = <AddShotDialog scene={details.scene} onClose={noop} onAdded={noop}/>;
    if (name === 'create-from') child = <CreateFromDialog scene={details.scene} initialMode={details.initialMode} onClose={noop} onCreated={noop}/>;
    if (name === 'remix') child = <RemixDialog imageId={details.image.id} onClose={noop} onRemixed={noop}/>;
    if (name === 'lightbox') child = <Lightbox render={details.render} onClose={noop}/>;
    return renderToStaticMarkup(<SetupContext.Provider value={noop}><FixtureContext.Provider value={store}>{child}</FixtureContext.Provider></SetupContext.Provider>);
  }
`
await build({
  stdin: { contents: entry, resolveDir: webRoot, loader: 'tsx' },
  bundle: true, platform: 'node', format: 'cjs', outfile: join(bundleRoot, 'catalog.cjs'),
  logLevel: 'silent', jsx: 'automatic',
  plugins: [{ name: 'synthetic-loaded-state', setup(builder) {
    builder.onLoad({ filter: /\/catalog\/store\.tsx$/ }, async args => ({
      contents: (await readFile(args.path, 'utf8')) + '\nexport { Ctx as FixtureContext };', loader: 'tsx',
    }))
    builder.onLoad({ filter: /\/catalog\/(components\/(CardView|OutfitDrawer|ImageDrawer|SettingsPage|JobDock|PromptSettings)\.tsx|sceneWindow\.ts)$/ }, async args => {
      const component = args.path.match(/([^/]+)\.tsx?$/)![1]!
      let source = await readFile(args.path, 'utf8')
      for (const [original, replacement] of component === 'PromptSettings' ? promptSeeds : [seeds[component]!]) {
        assert.equal(source.split(original).length, 2, `${component} state fixture must match exactly once`)
        source = source.replace(original, replacement)
      }
      return { contents: source, loader: 'tsx' }
    })
  } }],
})
const require = createRequire(import.meta.url)
const catalog = require(join(bundleRoot, 'catalog.cjs')) as {
  render: (name: string, store: Record<string, unknown>, details: Record<string, unknown>) => string;
  boot: (meta: Meta) => string;
}
const storage = new Map<string, string>()
const stubStorage = {
  getItem: (key: string) => storage.get(key) ?? null,
  setItem: (key: string, value: string) => { storage.set(key, value) },
  removeItem: (key: string) => { storage.delete(key) },
}
const descriptors = ['window', 'document', 'localStorage', 'sessionStorage', 'fetch'].map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)] as const)
Object.defineProperties(globalThis, {
  window: { configurable: true, value: { location: { hash: '', search: '' }, innerWidth: 1280, innerHeight: 900 } },
  document: { configurable: true, value: { documentElement: { lang: 'en', dir: 'ltr' } } },
  localStorage: { configurable: true, value: stubStorage },
  sessionStorage: { configurable: true, value: stubStorage },
  fetch: { configurable: true, value: () => { throw new Error('Rendering must not send requests') } },
})
after(() => {
  for (const [key, descriptor] of descriptors) {
    if (descriptor) Object.defineProperty(globalThis, key, descriptor)
    else Reflect.deleteProperty(globalThis, key)
  }
  Reflect.deleteProperty(globalThis, '__catalogFixture')
})

function store(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  const value: Record<string, unknown> = {
    meta, vocab: meta.categories.rpg, locale: 'en', cat: 'rpg', page: 'cards',
    cards: fixture.cards, scenes: fixture.scenes, gallery: fixture.gallery,
    jobs: [], clips: [], saveState: 'saved', loaded: true, galleryLoaded: true,
    working: false, toast: null, conflict: null, attributeRequest: null,
    openCardId: null, setViewId: null, writer: null, sceneDrawerId: null, imageDrawerId: null,
    viewer: null, cardFilters: [], sceneCast: [], backStack: [], mergeIds: [],
    labels: [{ id: 'label_fixture', name: 'Selected frames', rank: 1, n: 1 }],
  }
  for (const name of ['setLabels', 'loadLabels', 'setCat', 'setLocale', 'setPage', 'setOpenCardId',
    'setSetViewId', 'setWriter', 'setSceneDrawerId', 'setImageDrawerId', 'setViewer', 'setMergeIds',
    'setCardFilters', 'mergeScene', 'mergeCard', 'mergeRender', 'mergeClip', 'mergeLabel', 'dropFrames',
    'setSceneCast', 'navigate', 'goBack', 'setConflict', 'refresh', 'flash', 'save', 'action',
    'goToJobTarget', 'loadClips', 'requestAttributes']) value[name] = () => undefined
  return { ...value, ...overrides }
}

function render(name = 'app', overrides: Record<string, unknown> = {}, details: Record<string, unknown> = {}): string {
  return catalog.render(name, store(overrides), {
    card: fixture.cards[0], scene: fixture.scenes[0], image: fixture.images[0], ...settings, ...details,
  })
}

test('restored catalog renders populated character, scene, and gallery pages without network', () => {
  storage.clear()
  assert.match(render(), /Astronomer/)
  assert.match(render('app', { page: 'scenes' }), /Observatory/)
  const gallery = render('app', { page: 'gallery' })
  assert.match(gallery, /Observatory/)
  assert.match(gallery, /\/api\/studio\/media\/thumb\//)
  assert.doesNotMatch(gallery, /https?:\/\//)
})

test('existing character and outfit details consume complete saved API records', () => {
  storage.clear()
  assert.match(render('app', { openCardId: fixture.cards[0]!.id }), /Astronomer/)
  assert.match(render('app', { writer: { cardId: fixture.cards[0]!.id, outfitId: fixture.cards[0]!.outfits![0]!.id } }), /Travelling cloak/)
})

test('scene detail, scene drawer, and image drawer retain nested cast and render data', () => {
  storage.clear()
  assert.match(render('app', { page: 'scenes', setViewId: fixture.scenes[0]!.id }), /Lookout|LOOKOUT/)
  assert.match(render('app', { page: 'scenes', sceneDrawerId: fixture.scenes[0]!.id }), /Astronomer/)
  assert.match(render('app', { page: 'scenes', imageDrawerId: fixture.images[0]!.id }), /Dawn breaks above the clouds/)
})

test('creation and adaptation dialogs accept public vocabulary and nonempty casts', () => {
  storage.clear()
  for (const dialog of ['new-card', 'add-shot', 'create-from', 'remix']) {
    const output = render(dialog)
    assert.ok(output.length > 1000, `${dialog} must render its populated form`)
    assert.doesNotMatch(output, /Opening the catalog/)
  }
})

test('the duplicate step interpolates the real frame count into its choice', () => {
  storage.clear()
  const shots = fixture.scenes[0]!.image_count
  const asked = render('create-from', {}, { initialMode: 'duplicate' })
  assert.match(asked, shots === 1 ? /The same shot, prompt included/ : new RegExp(`The same ${shots} shots, prompts included`))
  assert.doesNotMatch(asked, /The same 0 shots/)
})

test('opening straight into the duplicate step skips the ask screen', () => {
  storage.clear()
  const asked = render('create-from')
  const duplicated = render('create-from', {}, { initialMode: 'duplicate' })
  assert.doesNotMatch(asked, /DUPLICATE SET/)
  assert.match(duplicated, /DUPLICATE SET/)
})

test('the hips-to-upper-thigh crop is hidden unless the pack declares explicit anatomy', () => {
  storage.clear()
  const rpg = meta.categories.rpg!
  const hidden = render('add-shot')
  assert.doesNotMatch(hidden, /hips-to-upper-thigh/)
  const shown = render('add-shot', {
    vocab: { ...rpg, capabilities: { ...rpg.capabilities, extended_framing: true } },
  })
  assert.match(shown, /hips-to-upper-thigh/)
})

test('gallery grouping and density preferences preserve nonempty saved work', () => {
  for (const group of ['set', 'cast']) {
    for (const density of ['full', 'compact', 'mini']) {
      storage.clear()
      storage.set('castden.gallery_group', group)
      storage.set('castden.gallery_density', density)
      const output = render('app', { page: 'gallery' })
      assert.match(output, group === 'set' ? /Observatory/ : /Astronomer/)
    }
  }
})

test('all restored settings tabs remain reachable without configured providers', () => {
  for (const tab of ['setup', 'history', 'farm', 'runpod', 'data', 'prompts']) {
    storage.clear()
    storage.set('castden.settings_tab', tab)
    const output = render('app', { page: 'settings' })
    assert.match(output, /SETTINGS/)
    if (['setup', 'farm', 'runpod', 'data'].includes(tab)) assert.match(output, /open setup/i)
  }
})

test('populated history and prompt settings render the saved and resolved instructions, and the body stays editable', () => {
  storage.clear()
  storage.set('castden.settings_tab', 'history')
  assert.match(render('app', { page: 'settings' }), /Observatory/)
  storage.set('castden.settings_tab', 'prompts')
  for (const promptTab of ['edit', 'laws', 'resolved', 'sample', 'history']) {
    const output = render('app', { page: 'settings' }, { promptTab })
    assert.match(output, /card_prompt/)
    if (promptTab === 'edit') {
      assert.match(output, /Synthetic prompt instructions/)
      assert.doesNotMatch(output, /readOnly=""/i)
    }
    if (promptTab === 'resolved') assert.match(output, /Synthetic compiled prompt instructions/)
  }
})

test('queued and failed jobs remain readable alongside a saved gallery', () => {
  storage.clear()
  const job = { id: 'job_fixture', target_type: 'image', target_id: fixture.images[0]!.id,
    scene_id: fixture.scenes[0]!.id, card_id: null, created_at: '2026-01-01', finished_at: null }
  const output = render('app', { page: 'gallery', jobs: [
    { ...job, lane: 'writer', kind: 'image_write', label: 'Prompt task', state: 'queued', error: null },
    { ...job, id: 'job_retry', lane: 'render', kind: 'image_render', label: 'Saved frame', state: 'error', error: 'Reconnect rendering in setup.' },
  ] }, { jobsOpen: true })
  assert.match(output, /Reconnect rendering in setup/)
  assert.match(output, /Observatory/)
})

test('empty and loading catalog states render without assuming saved records', () => {
  storage.clear()
  for (const page of ['cards', 'scenes', 'gallery']) {
    for (const loaded of [true, false]) {
      const output = render('app', { page, cards: [], scenes: [], gallery: [], loaded, galleryLoaded: loaded })
      assert.ok(output.length > 1000)
    }
  }
  assert.match(render('app', { meta: null, vocab: null }), /Opening the catalog/)
})

test('StoreProvider validates stale stored and URL categories before first render', () => {
  storage.clear()
  storage.set('castden.cat', 'removed-package')
  window.location.hash = '#removed-package/cards'
  const output = catalog.boot(meta)
  assert.match(output, /&quot;cat&quot;:&quot;rpg&quot;/)
  assert.doesNotMatch(output, /removed-package/)
  window.location.hash = ''
})
