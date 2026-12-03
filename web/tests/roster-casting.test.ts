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
const bundleRoot = await mkdtemp(join(tmpdir(), 'castden-roster-casting-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))
const outfile = join(bundleRoot, 'rosterStats.cjs')
await build({
  entryPoints: [join(webRoot, 'src/catalog/rosterStats.ts')], outfile, bundle: true, platform: 'node', format: 'cjs',
  logLevel: 'silent',
})
const { buildDraft, customBrief, rosterStats, signature, withPillText } = createRequire(import.meta.url)(outfile)

const flat = (key: string, label: string, options: string[], optional = false) => ({ key, label, options, optional })
const AXES = [
  flat('look', 'Look', ['Korean', 'Irish', 'Ethiopian']),
  {
    ...flat('hair_color', 'Colour', ['Soft black', 'Chestnut', 'Silver', 'White', 'Copper red']),
    groups: [
      { label: 'Dark', options: ['Soft black'] },
      { label: 'Warm', options: ['Chestnut', 'Copper red'] },
      { label: 'Grey', options: ['Silver', 'White'] },
    ],
  },
  flat('hair_length', 'Length', ['Buzzed', 'Jaw-length', 'Mid-back']),
  flat('hair_texture', 'Texture', ['Straight', 'Thick and coarse', 'Loose waves']),
  flat('hair_worn', 'Worn', ['Loose', 'Cornrows', 'Smoothed back', 'High ponytail']),
]
const CONFIG = {
  swatches: {}, swatch_words: [], pinned: [], clauses: {}, hair_order: ['hair_color', 'hair_length', 'hair_texture'],
  openers: { similar: 'S.', unique: 'U.', opposite: 'O.' }, closer: 'Write them as a portrait subject.',
  too_short: [], needs_length: [], group_axis: 'look', lead_axis: 'look', secondary_axis: 'heritage',
  excluded_axes: [], hair_worn_axis: 'hair_worn', hair_template: 'Hair: {value}{worn}.',
  hair_worn_template: ', worn {value}', hook: '', headline_age: '{age}', headline_prefix: 'A',
  headline_segments: [], headline_omit: [], compatibility: { left_axis: 'hair_length', right_axis: 'hair_worn' },
}
const CASTING = {
  never_deal: { hair_color: ['Silver', 'White'], hair_worn: ['High ponytail'] },
  worn_allowed_by_length: { Buzzed: ['Loose', 'Smoothed back'] },
  texture_allowed_by_length: { Buzzed: ['Straight', 'Thick and coarse'] },
}
const CARDS = [{ id: 'c1', look: 'Korean', hair_color: 'Chestnut', hair_length: 'Mid-back',
  hair_texture: 'Loose waves', hair_worn: 'Loose' }]
const stats = rosterStats(CARDS, AXES)
const taken = new Set(CARDS.map(card => signature(card, AXES)))
const KINDS = ['similar', 'unique', 'opposite']
const draws = (casting: unknown, locks: Record<string, string> = {}, n = 400): any[] => KINDS.flatMap(kind =>
  Array.from({ length: n }, () => buildDraft(kind, stats, AXES, taken, locks, [], CONFIG, casting)))

test('without the casting rules the drafts offer what the writer refuses (the defect)', () => {
  const all = draws(undefined)
  assert.ok(all.some(d => ['Silver', 'White'].includes(d.fields.hair_color)),
    'the fixture must exercise the rule, or the tests below prove nothing')
  assert.ok(all.some(d => d.fields.hair_length === 'Buzzed' && d.fields.hair_worn === 'Cornrows'))
})

test('no draft offers a never-dealt option', () => {
  for (const draft of draws(CASTING)) {
    assert.ok(!['Silver', 'White'].includes(draft.fields.hair_color), draft.fields.hair_color)
    assert.notEqual(draft.fields.hair_worn, 'High ponytail')
  }
})

test('no draft offers a worn style or a texture its length cannot hold', () => {
  for (const draft of draws(CASTING)) {
    if (draft.fields.hair_length !== 'Buzzed') continue
    assert.ok(['', 'Loose', 'Smoothed back'].includes(draft.fields.hair_worn), draft.fields.hair_worn)
    assert.ok(['', 'Straight', 'Thick and coarse'].includes(draft.fields.hair_texture), draft.fields.hair_texture)
  }
})

test('an operator lock outranks the never-deal list and the length rule', () => {
  for (const draft of draws(CASTING, { hair_color: 'Grey' }, 60)) {
    assert.ok(['Silver', 'White'].includes(draft.fields.hair_color), 'the pinned family is the pinned family')
  }
  for (const draft of draws(CASTING, { hair_length: 'Buzzed', hair_worn: 'Cornrows' }, 30)) {
    assert.equal(draft.fields.hair_length, 'Buzzed')
    assert.equal(draft.fields.hair_worn, 'Cornrows', 'both ends held: the stated pair stands')
  }
  for (const draft of draws(CASTING, { hair_length: 'Buzzed' }, 60)) {
    assert.equal(draft.fields.hair_length, 'Buzzed')
    assert.ok(['', 'Loose', 'Smoothed back'].includes(draft.fields.hair_worn))
  }
  for (const draft of draws(CASTING, { hair_worn: 'Cornrows' }, 60)) {
    assert.equal(draft.fields.hair_worn, 'Cornrows')
    assert.notEqual(draft.fields.hair_length, 'Buzzed', 'a length that cannot hold the held style moves')
  }
})
function seeded(seed: number) {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6D2B79F5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}
const GOLDEN_CONFIG = { ...CONFIG, too_short: ['Buzzed'], needs_length: ['High ponytail'], hook: 'Apart: {value}.' }
const GOLDEN = [
  {"kind": "similar", "fields": {"look": "Ethiopian", "hair_color": "Chestnut", "hair_length": "Mid-back", "hair_texture": "Thick and coarse", "hair_worn": "High ponytail"}, "swaps": ["look", "hair_worn", "hair_texture"], "brief": "S. Ethiopian. Hair: Chestnut, Mid-back, Thick and coarse, worn High ponytail. Apart: Ethiopian. Write them as a portrait subject."},
  {"kind": "similar", "fields": {"look": "Ethiopian", "hair_color": "Chestnut", "hair_length": "Jaw-length", "hair_texture": "Straight", "hair_worn": "Loose"}, "swaps": ["look", "hair_texture", "hair_length"], "brief": "S. Ethiopian. Hair: Chestnut, Jaw-length, Straight, worn Loose. Apart: Ethiopian. Write them as a portrait subject."},
  {"kind": "similar", "fields": {"look": "Ethiopian", "hair_color": "Copper red", "hair_length": "Mid-back", "hair_texture": "Thick and coarse", "hair_worn": "Loose"}, "swaps": ["look", "hair_color", "hair_texture"], "brief": "S. Ethiopian. Hair: Copper red, Mid-back, Thick and coarse, worn Loose. Apart: Ethiopian. Write them as a portrait subject."},
  {"kind": "similar", "fields": {"look": "Irish", "hair_color": "Chestnut", "hair_length": "Buzzed", "hair_texture": "Straight", "hair_worn": "Loose"}, "swaps": ["look", "hair_length", "hair_texture"], "brief": "S. Irish. Hair: Chestnut, Buzzed, Straight, worn Loose. Apart: Irish. Write them as a portrait subject."},
  {"kind": "similar", "fields": {"look": "Irish", "hair_color": "Copper red", "hair_length": "Jaw-length", "hair_texture": "Loose waves", "hair_worn": "Loose"}, "swaps": ["look", "hair_length", "hair_color"], "brief": "S. Irish. Hair: Copper red, Jaw-length, Loose waves, worn Loose. Apart: Irish. Write them as a portrait subject."},
  {"kind": "similar", "fields": {"look": "Ethiopian", "hair_color": "Silver", "hair_length": "Buzzed", "hair_texture": "Loose waves", "hair_worn": "Loose"}, "swaps": ["look", "hair_length", "hair_color"], "brief": "S. Ethiopian. Hair: Silver, Buzzed, Loose waves, worn Loose. Apart: Ethiopian. Write them as a portrait subject."},
  {"kind": "unique", "fields": {"look": "Ethiopian", "hair_color": "Soft black", "hair_length": "Jaw-length", "hair_texture": "Straight", "hair_worn": "Cornrows"}, "swaps": [], "brief": "U. Ethiopian. Hair: Soft black, Jaw-length, Straight, worn Cornrows. Write them as a portrait subject."},
  {"kind": "unique", "fields": {"look": "Irish", "hair_color": "Soft black", "hair_length": "Jaw-length", "hair_texture": "Loose waves", "hair_worn": "Cornrows"}, "swaps": [], "brief": "U. Irish. Hair: Soft black, Jaw-length, Loose waves, worn Cornrows. Write them as a portrait subject."},
  {"kind": "unique", "fields": {"look": "Irish", "hair_color": "Soft black", "hair_length": "Jaw-length", "hair_texture": "Thick and coarse", "hair_worn": "High ponytail"}, "swaps": [], "brief": "U. Irish. Hair: Soft black, Jaw-length, Thick and coarse, worn High ponytail. Write them as a portrait subject."},
  {"kind": "unique", "fields": {"look": "Ethiopian", "hair_color": "White", "hair_length": "Buzzed", "hair_texture": "Straight", "hair_worn": "Smoothed back"}, "swaps": [], "brief": "U. Ethiopian. Hair: White, Buzzed, Straight, worn Smoothed back. Write them as a portrait subject."},
  {"kind": "unique", "fields": {"look": "Korean", "hair_color": "Soft black", "hair_length": "Jaw-length", "hair_texture": "Loose waves", "hair_worn": "Cornrows"}, "swaps": [], "brief": "U. Korean. Hair: Soft black, Jaw-length, Loose waves, worn Cornrows. Write them as a portrait subject."},
  {"kind": "unique", "fields": {"look": "Irish", "hair_color": "Soft black", "hair_length": "Jaw-length", "hair_texture": "Straight", "hair_worn": "High ponytail"}, "swaps": [], "brief": "U. Irish. Hair: Soft black, Jaw-length, Straight, worn High ponytail. Write them as a portrait subject."},
  {"kind": "opposite", "fields": {"look": "Ethiopian", "hair_color": "Soft black", "hair_length": "Buzzed", "hair_texture": "Thick and coarse", "hair_worn": "Smoothed back"}, "swaps": [], "brief": "O. Ethiopian. Hair: Soft black, Buzzed, Thick and coarse, worn Smoothed back. Write them as a portrait subject."},
  {"kind": "opposite", "fields": {"look": "Ethiopian", "hair_color": "White", "hair_length": "Jaw-length", "hair_texture": "Thick and coarse", "hair_worn": "Cornrows"}, "swaps": [], "brief": "O. Ethiopian. Hair: White, Jaw-length, Thick and coarse, worn Cornrows. Write them as a portrait subject."},
  {"kind": "opposite", "fields": {"look": "Irish", "hair_color": "Silver", "hair_length": "Buzzed", "hair_texture": "Loose waves", "hair_worn": "Smoothed back"}, "swaps": [], "brief": "O. Irish. Hair: Silver, Buzzed, Loose waves, worn Smoothed back. Write them as a portrait subject."},
  {"kind": "opposite", "fields": {"look": "Korean", "hair_color": "Soft black", "hair_length": "Jaw-length", "hair_texture": "Loose waves", "hair_worn": "High ponytail"}, "swaps": [], "brief": "O. Korean. Hair: Soft black, Jaw-length, Loose waves, worn High ponytail. Write them as a portrait subject."},
  {"kind": "opposite", "fields": {"look": "Korean", "hair_color": "Soft black", "hair_length": "Mid-back", "hair_texture": "Loose waves", "hair_worn": "Cornrows"}, "swaps": [], "brief": "O. Korean. Hair: Soft black, Mid-back, Loose waves, worn Cornrows. Write them as a portrait subject."},
  {"kind": "opposite", "fields": {"look": "Irish", "hair_color": "Soft black", "hair_length": "Jaw-length", "hair_texture": "Thick and coarse", "hair_worn": "Smoothed back"}, "swaps": [], "brief": "O. Irish. Hair: Soft black, Jaw-length, Thick and coarse, worn Smoothed back. Write them as a portrait subject."}
]
const goldenDraws = (casting: unknown) => {
  const real = Math.random
  Math.random = seeded(20261004)
  try {
    return KINDS.flatMap(kind => Array.from({ length: 6 }, () => {
      const d = buildDraft(kind, stats, AXES, taken, {}, [], GOLDEN_CONFIG, casting)
      return { kind: d.kind, fields: d.fields, swaps: d.swaps, brief: d.brief }
    }))
  } finally { Math.random = real }
}

test('a setting that declares no casting rules drafts byte for byte as it always did', () => {
  assert.deepEqual(goldenDraws(undefined), GOLDEN)
  assert.deepEqual(goldenDraws({}), GOLDEN)
  assert.deepEqual(goldenDraws({ mark_needs_asking: ['scar', 'burn', 'wound', 'gash'] }), GOLDEN)
})

const CUSTOM = { custom_closer: true }

test('the custom card wraps the typed sentence in the pack closer when the pack declares it', () => {
  assert.equal(customBrief('A tall archivist in a wool coat', CONFIG, CUSTOM),
    'A tall archivist in a wool coat. Write them as a portrait subject.')
  assert.equal(customBrief('  A tall archivist.  ', CONFIG, CUSTOM), 'A tall archivist. Write them as a portrait subject.')
  assert.equal(customBrief('Who is she?', CONFIG, CUSTOM), 'Who is she? Write them as a portrait subject.')
  assert.equal(customBrief('', CONFIG, CUSTOM), '', 'no brief, no writer run')
  assert.equal(customBrief('   ', CONFIG, CUSTOM), '')
  assert.equal(customBrief('A tall archivist', undefined, CUSTOM), 'A tall archivist')
  assert.equal(customBrief('A tall archivist', { ...CONFIG, closer: '' }, CUSTOM), 'A tall archivist')
})

test('a pack that does not declare the custom closer keeps the typed sentence alone', () => {
  assert.equal(customBrief('A wandering paladin', CONFIG), 'A wandering paladin')
  assert.equal(customBrief('A wandering paladin', CONFIG, undefined), 'A wandering paladin')
  assert.equal(customBrief('A wandering paladin', CONFIG, {}), 'A wandering paladin')
  assert.equal(customBrief('A wandering paladin', CONFIG, { mark_needs_asking: ['scar'] }), 'A wandering paladin')
  assert.equal(customBrief('A wandering paladin', CONFIG, { custom_closer: false }), 'A wandering paladin')
  assert.equal(customBrief('  A wandering paladin  ', CONFIG), 'A wandering paladin', 'trimmed as before')
})
test('a seeded draft is the same draft every time, and another roll is another draft', () => {
  for (const kind of KINDS) {
    const a = buildDraft(kind, stats, AXES, taken, {}, [], CONFIG, CASTING, 'wall|pins|' + kind + '|0')
    const b = buildDraft(kind, stats, AXES, taken, {}, [], CONFIG, CASTING, 'wall|pins|' + kind + '|0')
    assert.deepEqual(a, b)
  }
  const rolls = new Set(Array.from({ length: 12 }, (_, i) =>
    JSON.stringify(buildDraft('unique', stats, AXES, taken, {}, [], CONFIG, CASTING, 'wall|pins|unique|' + i).fields)))
  assert.ok(rolls.size > 1, 'the re-roll counter moves the draft')
})

test('similar moves two hair axes and one more; every kind says what it lights', () => {
  for (let i = 0; i < 40; i++) {
    const s = buildDraft('similar', stats, AXES, taken, {}, [], CONFIG, CASTING, 'sim|' + i)
    const hair = s.swaps.filter((k: string) => k.startsWith('hair_'))
    assert.ok(s.swaps.length === 3 && hair.length === 2, JSON.stringify(s.swaps))
    assert.deepEqual(s.changed, s.swaps)
    for (const kind of ['unique', 'opposite']) {
      const d = buildDraft(kind, stats, AXES, taken, {}, [], CONFIG, CASTING, kind + '|' + i)
      assert.ok(d.changed.length > 0, kind + ' lights what sets her apart')
      for (const key of d.changed) assert.ok(d.fields[key], key)
    }
  }
})

test('a group never offers a value the menu does not hold', () => {
  const axes = [...AXES.filter((a: { key: string }) => a.key !== 'hair_length'),
    { ...flat('hair_length', 'Length', ['Buzzed', 'Mid-back']),
      groups: [{ label: 'Short', options: ['Buzzed', 'Chin-length'] }, { label: 'Long', options: ['Mid-back', 'Collarbone'] }] }]
  const st = rosterStats(CARDS, axes)
  for (let i = 0; i < 60; i++) for (const kind of KINDS) {
    const d = buildDraft(kind, st, axes, taken, {}, [], CONFIG, CASTING, 'g|' + kind + '|' + i)
    assert.ok(['Buzzed', 'Mid-back'].includes(d.fields.hair_length), d.fields.hair_length)
  }
})

test('a pack declaring brief_facts_only keeps the facts in the fields and the brief empty', () => {
  const facts = { ...CASTING, brief_facts_only: true }
  for (const kind of KINDS) {
    const d = buildDraft(kind, stats, AXES, taken, {}, [], { ...CONFIG, hook: 'Apart: {value}.' }, facts, 'facts|' + kind)
    assert.equal(d.brief, '', 'no second copy of the fields')
    assert.ok(Object.values(d.fields).some(Boolean), 'the facts are in the fields')
  }
  assert.equal(customBrief('A tall archivist', CONFIG, { custom_closer: true, brief_facts_only: true }), 'A tall archivist')
})

test('a pill sentence after typed words starts a sentence of its own', () => {
  const pills = [{ key: 'freckles', label: 'Freckles', text: 'Freckles.' }]
  assert.equal(withPillText('Redhead pale skin with freckles', ['freckles'], pills),
               'Redhead pale skin with freckles. Freckles.')
  assert.equal(withPillText('A tall archivist.', ['freckles'], pills), 'A tall archivist. Freckles.')
  assert.equal(withPillText('A tall archivist', [], pills), 'A tall archivist')
  assert.equal(withPillText('', ['freckles'], pills), '')
})

test('the RPG theme offers men and women, and deals neutral or creature heroes only when asked', () => {
  const genre = JSON.parse(readFileSync(fileURLToPath(new URL('../../packages/rpg/genre.json', import.meta.url)), 'utf8'))
  const axes = genre.form.axes.map((axis: Record<string, unknown>) => ({ ...axis, label: axis.key }))
  const hero = (index: number) => ({ id: `c${index}`, gender: 'Female', look: 'Human', heritage: '', char_class: 'Knight', hair_color: 'Chestnut', hair_length: 'Long', build: 'Wiry', age: 30 })
  const wall = rosterStats([0, 1, 2, 3, 4].map(hero), axes)
  const dealt: Record<string, Set<string>> = { similar: new Set(), unique: new Set(), opposite: new Set() }
  for (const kind of Object.keys(dealt)) {
    for (let index = 0; index < 60; index += 1) {
      const draft = buildDraft(kind, wall, axes, new Set(), {}, [], genre.authoring.roster, genre.form.casting, `${kind}-${index}`)
      dealt[kind]!.add(draft.fields.gender ?? '')
    }
  }
  for (const kind of Object.keys(dealt)) {
    assert.ok(dealt[kind]!.has('Male'), `five women on the wall must not keep ${kind} drafts female`)
    assert.ok(!dealt[kind]!.has('Neutral') && !dealt[kind]!.has('Creature'), 'the writer takes those only when the brief asks')
  }
  assert.ok(genre.authoring.roster.headline_segments[0].keys.includes('gender'), 'the draft card has to say which it is')
})

