import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { execFileSync } from 'node:child_process';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const args = Object.fromEntries(process.argv.slice(2).map((arg, i, all) =>
  arg.startsWith('--') ? [arg.slice(2), all[i + 1]] : []).filter(pair => pair.length));
assert(args.browser && args.playwright && args.python && args.url && args.hero && args.armor && args.set,
  'Supply --browser CHROMIUM --playwright PLAYWRIGHT_MODULE --python PYTHON_WITH_PILLOW --url CASTMAKER_ADDRESS --hero NAME --armor NAME --set TITLE [--age N --brief TEXT]');
const { chromium } = await import(pathToFileURL(resolve(args.playwright)));
const base = new URL(args.url);
assert(['127.0.0.1', 'localhost'].includes(base.hostname), 'Capture only a Castmaker running on this computer');
const output = join(root, 'docs/assets/screenshots');
const manifestPath = join(output, 'manifest.json');
const manifest = JSON.parse(await readFile(manifestPath, 'utf8'));
const FONTS = new Set(['fonts.googleapis.com', 'fonts.gstatic.com']);
const sha = data => createHash('sha256').update(data).digest('hex');

async function api(path) {
  const response = await fetch(new URL(path, base));
  assert.equal(response.status, 200, `${path} answered ${response.status}`);
  return response.json();
}
const cards = (await api('/api/studio/cards?category=rpg')).cards;
const hero = cards.find(card => card.name === args.hero);
assert(hero, `No hero named ${args.hero}`);
const scenes = (await api('/api/studio/scenes?category=rpg')).scenes;
const set = scenes.find(scene => scene.title === args.set);
assert(set, `No set titled ${args.set}`);
const at = hash => new URL(`/?view=studio${hash}`, base).href;

const browser = await chromium.launch({executablePath:resolve(args.browser),headless:true});
const blocked = [];
let shown = new Map();
try {
  const context = await browser.newContext({viewport:{width:1440,height:1000},deviceScaleFactor:1,colorScheme:'dark',reducedMotion:'reduce'});
  await context.addInitScript(() => {
    try {
      localStorage.setItem('castden.first_use_notice.accepted', 'accepted');
      localStorage.setItem('castden.first_steps', JSON.stringify({status:'closed',opened:true,gallery:true,folded:true}));
    } catch {}
  });
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.host === base.host || FONTS.has(url.hostname)) return route.continue();
    blocked.push(url.href);
    return route.abort();
  });
  const page = await context.newPage();
  page.on('response', async response => {
    const url = new URL(response.url());
    if (url.host !== base.host || !/^\/(?:api\/studio\/)?media\//.test(url.pathname) || response.status() !== 200) return;
    try { const body = await response.body(); shown.set(sha(body), body.length); } catch {}
  });
  const open = async hash => { await page.goto('about:blank'); await page.goto(at(hash)); };
  const steps = [
    ['first-new-hero', 'The NEW HERO lightbox with an exact age and a two-line brief, before WRITE & RENDER.', 'web/src/catalog/components/NewCardDialog.tsx', async () => {
      await open('#/rpg/cards');
      await page.getByText('+ NEW HERO', {exact:true}).first().click();
      await page.getByText('DISTINCT COMBINATIONS', {exact:true}).waitFor();
      const selects = page.locator('select');
      for (let i = 0; args.age && i < await selects.count(); i++) {
        if (await selects.nth(i).locator('option', {hasText: new RegExp(`^${args.age}$`)}).count()) { await selects.nth(i).selectOption({label:args.age}); break; }
      }
      if (args.brief) await page.locator('textarea').first().fill(args.brief);
    }],
    ['first-hero', `The finished hero card: ${hero.name}, the portrait and the armory.`, 'web/src/catalog/components/CardView.tsx', async () => {
      await open(`#/rpg/cards/${hero.id}`);
      await page.getByText(args.armor, {exact:true}).first().waitFor();
    }],
    ['first-new-armor', 'The armor picker that the + tile in the ARMORY opens: style, look, palette, ready.', 'web/src/catalog/components/LookPicker.tsx', async () => {
      await open(`#/rpg/cards/${hero.id}`);
      await page.getByText(args.armor, {exact:true}).first().waitFor();
      await page.getByText('+', {exact:true}).last().click();
      await page.getByText('STYLE', {exact:true}).first().waitFor();
    }],
    ['first-armor', `An armor and its own picture: ${args.armor}.`, 'web/src/catalog/components/OutfitDrawer.tsx', async () => {
      await open(`#/rpg/cards/${hero.id}`);
      await page.getByText(args.armor, {exact:true}).first().click();
      await page.getByRole('button', {name:'+ NEW SET', exact:true}).waitFor();
    }],
    ['first-new-set', 'The small NEW SET lightbox on an armor: frame shape, number of pictures, intensity and an optional brief.', 'web/src/catalog/components/OutfitDrawer.tsx', async () => {
      await open(`#/rpg/cards/${hero.id}`);
      await page.getByText(args.armor, {exact:true}).first().click();
      await page.getByRole('button', {name:'+ NEW SET', exact:true}).click();
      await page.getByRole('button', {name:/QUEUE SET/}).waitFor();
    }],
    ['first-set-advanced', 'The advanced set editor, the side drawer behind EDIT SET: location, direction, cast, style and writer.', 'web/src/catalog/components/SceneDrawer.tsx', async () => {
      await open(`#/rpg/scenes/${set.id}?set=${set.id}`);
      await page.getByText(/GENERATE SET|REGENERATE SET/).first().waitFor();
    }],
    ['first-set', `The finished set, ${set.title}, with its ten pictures.`, 'web/src/catalog/components/SetView.tsx', async () => {
      await open(`#/rpg/scenes/${set.id}`);
      await page.getByText(set.title, {exact:true}).first().waitFor();
    }],
    ['first-gallery', `The Gallery with the pictures of ${set.title}.`, 'web/src/catalog/components/Gallery.tsx', async () => {
      await open('#/rpg/gallery');
      await page.getByText('GO TO SCENE', {exact:false}).first().waitFor();
    }],
  ];
  const evidence = [];
  for (const [name, caption, source, act] of steps) {
    shown = new Map();
    await act();
    await page.waitForFunction(() => [...document.images].filter(image => {
      const box = image.getBoundingClientRect();
      return box.bottom > 0 && box.top < innerHeight && box.width > 0;
    }).every(image => image.complete && image.naturalWidth > 0), null, {timeout:30000});
    await page.evaluate(async () => {
      await document.fonts.ready;
      await new Promise(done => setTimeout(done, 400));
      await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
    });
    const file = join(output, `${name}.png`);
    await page.screenshot({path:file,animations:'disabled'});
    execFileSync(args.python, [join(root, 'tools/docs_capture/strip_png.py'), file]);
    const bytes = await readFile(file);
    assert(shown.size > 0, `${name}: no picture from the library was shown`);
    manifest.screenshots[`${name}.png`] = {sha256:sha(bytes),width:1440,height:1000,caption,source,
      source_sha256:sha(await readFile(join(root, source))),captured_from:'example-library',
      example_renders:Object.fromEntries([...shown.keys()].sort().map(digest => [`example-${digest.slice(0, 12)}.jpg`, digest]))};
    evidence.push({file:`${name}.png`,text:(await page.locator('body').innerText()).slice(0, 6000)});
  }
  assert.equal(blocked.length, 0, `Capture tried to reach other hosts: ${blocked.slice(0, 3).join(', ')}`);
  manifest.screenshots = Object.fromEntries(Object.entries(manifest.screenshots).sort(([a], [b]) => a.localeCompare(b)));
  await writeFile(manifestPath, JSON.stringify(manifest, null, 2) + '\n');
  const evidencePath = join(tmpdir(), 'castmaker-app-capture-text.json');
  await writeFile(evidencePath, JSON.stringify(evidence, null, 2) + '\n');
  console.log(JSON.stringify({screenshots:steps.length,blocked:blocked.length,visibleTextEvidence:evidencePath}));
} finally {
  await browser.close();
}
