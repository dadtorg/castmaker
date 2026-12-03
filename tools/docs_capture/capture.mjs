                                                                           
                                                                               
                                                                               
   
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';
import { existsSync } from 'node:fs';
import { mkdtemp, readFile, mkdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { execFileSync } from 'node:child_process';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const web = join(root, 'web');
const args = Object.fromEntries(process.argv.slice(2).map((arg, i, all) =>
  arg.startsWith('--') ? [arg.slice(2), all[i + 1]] : []).filter(pair => pair.length));
assert(args.browser && args.playwright && args.python,
  'Supply --browser CHROMIUM --playwright PLAYWRIGHT_MODULE --python PYTHON_WITH_PILLOW [--examples EXAMPLE_RENDERS]');
const examples = args.examples ? resolve(args.examples) : '';
const origin = 'http://castmaker.example';
const require = createRequire(join(web, 'package.json'));
const { build } = require('esbuild');
const { chromium } = await import(pathToFileURL(resolve(args.playwright)));
const temporary = await mkdtemp(join(tmpdir(), 'castden-docs-fixtures-'));
const output = join(root, 'docs/assets/screenshots');
await mkdir(output, { recursive: true });
const seeds = {
  CardView: ['useState<Card | null>(null)', 'useState<Card | null>(globalThis.__docsFixture.card)'],
  OutfitDrawer: ['useState<Card | null>(null)', 'useState<Card | null>(globalThis.__docsFixture.card)'],
  sceneWindow: ['useState<WindowState>({ items: [], total: 0, loaded: false, error: null })', 'useState<WindowState>(globalThis.__docsFixture.sceneWindow)'],
  JobDock: ['const [open, setOpen] = useState(false)', 'const [open, setOpen] = useState(globalThis.__docsFixture.jobsOpen ?? false)'],
  Frame: ['const [shown, setShown] = useState(false)', 'const [shown, setShown] = useState(true)'],
  parts: ['const [trace, setTrace] = useState<number[]>([])', 'const [trace, setTrace] = useState<number[]>(globalThis.__docsFixture?.trace ?? [])'],
};
const entry = `
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import App from './src/catalog/App';
import {FixtureContext} from './src/catalog/store';
import {SetupContext} from './src/catalog/integration';
import {setStrings} from './src/catalog/i18n';
import {Welcome, Step, Working, Finished} from './src/onboard/Onboard';
import {cardsFor} from './src/onboard/cards';
import {DocumentationLink} from './src/DocumentationLink';
const noop = () => {};
const report = async () => ({text: ''});
function setup(details) {
 const fx = details.setup;
 if (details.setupKind === 'working') return <Working job={fx[details.job]} version="1.0.0" fetchReport={report} onDismiss={noop}/>;
 if (details.setupKind === 'finished') return <Finished ladder={fx.finished} frame={details.frame ?? ''} onWriter={noop} version="1.0.0"/>;
 const ladder = {...fx.ladder, stages: fx.ladder.stages.map(one => one.id === 'renderer' ? {...one, mode: details.mode ?? one.mode} : one)};
 const card = cardsFor(ladder).find(one => one.id === details.card);
 const stage = ladder.stages.find(one => one.id === card.stage);
 return <Step stage={stage} card={card} step={details.step} of={4} done={false} busy="" moving={false} says="" said="" frame="" readOnly={false} version="1.0.0" ahead={details.card === 'renderer.setup' ? fx.plan : null} asking={false} fetchReport={report} onRecheck={noop} onNext={noop} onBack={noop} onChoose={noop} onSave={async () => true} onRun={noop} foreignConfirm={null}/>;
}
export function render(name, store, details) {
 globalThis.__docsFixture = {...details, sceneWindow: {items:store.scenes,total:store.scenes.length,loaded:true,error:null}};
 setStrings(store.meta.strings, store.locale);
 const child = name === 'setup' ? <Welcome onBegin={noop} loading={false} version="0.1.0"/> : name.startsWith('setup-') ? setup(details) :
   <SetupContext.Provider value={noop}><FixtureContext.Provider value={store}><App/></FixtureContext.Provider></SetupContext.Provider>;
 return renderToStaticMarkup(<><DocumentationLink/><div className={name.startsWith('setup') ? 'castden-screen--setup' : 'castden-screen--studio'}>{child}</div></>);
}`;

let browser;
try {
  const bundled = await build({ stdin: { contents: entry, resolveDir: web, loader: 'tsx' },
    bundle: true, platform: 'node', format: 'cjs', outfile: join(temporary, 'fixture.cjs'),
    jsx: 'automatic', logLevel: 'silent', metafile:true, absWorkingDir:root, plugins: [{ name: 'docs-fixture-state', setup(builder) {
      builder.onLoad({ filter: /\/(store|Onboard|CardView|OutfitDrawer|sceneWindow|JobDock|Frame|parts)\.tsx?$/ }, async ({path}) => {
        let source = await readFile(path, 'utf8');
        const name = path.match(/([^/]+)\.tsx?$/)[1];
        if (name === 'store') source += '\nexport { Ctx as FixtureContext };';
        if (name === 'Onboard') source += '\nexport { Welcome, Working, Finished };';
        if (seeds[name]) {
          const [before, after] = seeds[name];
          assert.equal(source.split(before).length, 2, `${name} fixture seed must match once`);
          source = source.replace(before, after);
        }
        return { contents: source, loader: 'tsx' };
      });
    }}],
  });
  const fixture = JSON.parse(await readFile(join(web, 'tests/fixtures/catalog-data.json'), 'utf8'));
  const setupFlow = JSON.parse(await readFile(join(web, 'tests/fixtures/setup-flow.json'), 'utf8'));
  const example = JSON.parse(await readFile(join(web, 'tests/fixtures/example-frame.json'), 'utf8'));
                                                                               
                                                                               
  function noImages(value) {
    if (Array.isArray(value)) return value.map(noImages);
    if (!value || typeof value !== 'object') return value;
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key,
      key === 'current_render' || key.endsWith('_render') || key === 'file_path' || key === 'cover' ? null :
      key === 'renders' ? [] : key === 'render_count' || key === 'rendered_count' ? 0 :
      key === 'state' && item === 'rendered' ? 'prompt_ready' :
      key === 'has_render' ? false : noImages(item)]));
  }
  const data = noImages(fixture);
  const strings = JSON.parse(await readFile(join(root, 'packages/locales/en.json'), 'utf8'));
  const meta = {...data.meta, strings};
                                                                                                       
  const seeded = [['castden.first_use_notice.accepted', 'accepted'],
    ['castden.first_steps', JSON.stringify({status:'closed',opened:true,gallery:true,folded:true})]];
  const stored = new Map(seeded);
  const storage = {getItem: key => stored.get(key) ?? null, setItem: (key,value) => stored.set(key,value), removeItem: key => stored.delete(key)};
  Object.defineProperties(globalThis, {
    window: { configurable:true, value:{location:{hash:'',search:''},innerWidth:1440,innerHeight:1000,addEventListener:()=>{},removeEventListener:()=>{},dispatchEvent:()=>true,localStorage:storage} },
    document: { configurable:true, value:{documentElement:{lang:'en',dir:'ltr'},addEventListener:()=>{}} },
    localStorage: { configurable:true, value:storage }, sessionStorage: { configurable:true, value:storage },
    fetch: { configurable:true, value:() => { throw new Error('Documentation fixtures cannot request services'); } },
  });
  const component = require(join(temporary, 'fixture.cjs'));
  function store(overrides={}) {
    const value = {meta,vocab:meta.categories.rpg,locale:'en',cat:'rpg',page:'cards',
      cards:data.cards,scenes:data.scenes,gallery:[],jobs:[],clips:[],saveState:'saved',loaded:true,galleryLoaded:true,
      working:false,toast:null,conflict:null,attributeRequest:null,openCardId:null,setViewId:null,writer:null,
      sceneDrawerId:null,imageDrawerId:null,viewer:null,cardFilters:[],sceneCast:[],backStack:[],mergeIds:[],labels:[]};
    for (const name of ['setLabels','loadLabels','setCat','setLocale','setPage','setOpenCardId','setSetViewId','setWriter',
      'setSceneDrawerId','setImageDrawerId','setViewer','setMergeIds','setCardFilters','mergeScene','mergeCard','mergeRender',
      'mergeClip','mergeLabel','dropFrames','setSceneCast','navigate','goBack','setConflict','refresh','flash','save','action',
      'goToJobTarget','loadClips','requestAttributes']) value[name] = () => undefined;
    return {...value,...overrides};
  }
  const job = {id:'job_example',target_type:'image',target_id:data.images[0].id,scene_id:data.scenes[0].id,
    card_id:null,created_at:'2026-01-01',finished_at:null};
  const captures = [
    ['setup', {}, {}, 'web/src/onboard/Onboard.tsx', 'First-run welcome, showing BEGIN. Synthetic example; no setup actions have run.'],
    ['setup-machine', {}, {setup:setupFlow, card:'machine', step:1}, 'web/src/onboard/Onboard.tsx', 'Setup step 1, this computer: every check passes. Synthetic example; no setup actions have run.'],
    ['setup-renderer', {}, {setup:setupFlow, card:'renderer.choose', step:2, mode:''}, 'web/src/onboard/Onboard.tsx', 'Setup step 2, choosing a renderer: renting a GPU or using your own ComfyUI. Synthetic example.'],
    ['setup-writer', {}, {setup:setupFlow, card:'writer.key', step:2}, 'web/src/onboard/Onboard.tsx', 'The OpenRouter key screen after the key is saved, before TEST THE WRITER. Synthetic example; no request was sent.'],
    ['setup-runpod', {}, {setup:setupFlow, card:'renderer.runpod', step:2}, 'web/src/onboard/Onboard.tsx', 'The RunPod key screen after the key is saved: qualified release, synthetic credit and key permissions. No account was contacted.'],
    ['setup-civitai', {}, {setup:setupFlow, card:'renderer.civitai', step:2}, 'web/src/onboard/Onboard.tsx', 'The Civitai token screen listing the five RPG model files. Synthetic example.'],
    ['setup-plan', {}, {setup:setupFlow, card:'renderer.setup', step:2}, 'web/src/onboard/Onboard.tsx', 'The rental plan before anything is rented: disk, files, machine, spending limit and shutdown. Synthetic prices.'],
    ['setup-installing', {}, {setup:setupFlow, setupKind:'working', job:'installing', trace:setupFlow.trace}, 'web/src/onboard/Onboard.tsx', 'The renderer installing, step 5 of 12, downloading the model files. Synthetic progress; nothing was rented.'],
    ['setup-done', {}, {setup:setupFlow, setupKind:'working', job:'done'}, 'web/src/onboard/Onboard.tsx', 'The renderer is set up: 12 of 12 steps and a first frame. Synthetic address and disk.'],
    ['setup-finished', {}, {setup:setupFlow, setupKind:'finished', frame:example.first_frame}, 'web/src/onboard/Onboard.tsx', 'Setup finished, with the first frame and how to start Castmaker next time. Synthetic setup state with an example render.', true],
    ['studio', {}, {}, 'web/src/catalog/components/CardWall.tsx', 'Studio character wall with invented Astronomer and Wayfinder records and empty image placeholders.'],
    ['character', {openCardId:data.cards[0].id}, {}, 'web/src/catalog/components/CardView.tsx', 'Astronomer character detail with synthetic saved fields; no rendered portrait.'],
    ['scene', {page:'scenes',setViewId:data.scenes[0].id}, {}, 'web/src/catalog/components/SetView.tsx', 'Observatory scene and its synthetic shot list; no generated images.'],
    ['queue', {page:'scenes',jobs:[
      {...job,lane:'writer',kind:'image_write',label:'Prompt task',state:'queued',error:null},
      {...job,id:'job_retry',lane:'render',kind:'image_render',label:'Saved frame',state:'error',error:'Reconnect rendering in setup.'},
    ]}, {jobsOpen:true}, 'web/src/catalog/components/JobDock.tsx', 'Expanded task queue with one synthetic queued prompt and one synthetic rendering error. No jobs were submitted.'],
    ['settings', {page:'settings'}, {}, 'web/src/catalog/components/SettingsPage.tsx', 'Settings setup tab with Your Studio connections and OPEN SETUP. No provider credentials are present.'],
    ['wardrobe', {writer:{cardId:data.cards[0].id,outfitId:data.cards[0].outfits[0].id}}, {}, 'web/src/catalog/components/OutfitDrawer.tsx', 'Travelling cloak outfit editor for the invented Astronomer; empty image placeholder.'],
    ['gallery', {page:'gallery'}, {}, 'web/src/catalog/components/Gallery.tsx', 'Empty Gallery showing its actual no-frames state; no rendered media loaded.'],
  ];
  const previous = existsSync(join(output,'manifest.json')) ? JSON.parse(await readFile(join(output,'manifest.json'),'utf8')) : {screenshots:{}};
  const css = await readFile(join(web, 'src/catalog/styles.css'), 'utf8');
  browser = await chromium.launch({executablePath:resolve(args.browser),headless:true});
  const context = await browser.newContext({viewport:{width:1440,height:1000},deviceScaleFactor:1,colorScheme:'dark',reducedMotion:'reduce'});
  const requests = [];
  let served = new Set();
  await context.route('**/*', async route => {
    const url = new URL(route.request().url());
    const media = url.origin === origin && url.pathname.match(/^\/(?:api\/studio\/media\/(?:thumb\/[a-z]+\/)?renders\/|media\/)(example-[a-z0-9-]+\.jpg)$/);
    if (examples && media && existsSync(join(examples, media[1]))) {
      served.add(media[1]);
      return route.fulfill({status:200,contentType:'image/jpeg',body:await readFile(join(examples, media[1]))});
    }
    requests.push(url.href);
    return route.abort();
  });
  const inputs = {};
  const sourceFiles = [...Object.keys(bundled.metafile.inputs).filter(name => name.startsWith('web/src/')),
    'web/src/catalog/styles.css','web/tests/fixtures/catalog-data.json','web/tests/fixtures/setup-flow.json','web/tests/fixtures/example-frame.json','packages/locales/en.json',
    'tools/docs_capture/capture.mjs','tools/docs_capture/strip_png.py'];
  for (const name of [...new Set(sourceFiles)].sort())
    inputs[name] = createHash('sha256').update(await readFile(join(root,name))).digest('hex');
  const manifest = {schema:1,current_ui:{
    sha256:createHash('sha256').update(JSON.stringify(inputs)).digest('hex'),inputs,
  },screenshots:{}};
  const evidence = [];
  for (const [name, overrides, details, source, caption, usesExamples] of captures) {
    if (usesExamples && !examples) {
      assert(previous.screenshots[`${name}.png`]?.example_renders && existsSync(join(output,`${name}.png`)),
        `${name}: needs --examples, the folder of example renders named in web/tests/fixtures/example-frame.json`);
      manifest.screenshots[`${name}.png`] = previous.screenshots[`${name}.png`];
      continue;
    }
    served = new Set();
                                                                              
                                                                     
    const page = await context.newPage();
    stored.clear();
    for (const [key, value] of seeded) stored.set(key, value);
    const html = component.render(name,store(overrides),{card:data.cards[0],...details});
    assert(usesExamples ? html.includes('<img') : !html.includes('<img'), `${name}: only example captures may show media`);
    await page.setContent(`<!doctype html><html lang="en"><meta charset="utf-8"><base href="${origin}/"><title>Castmaker documentation example</title><style>${css}
body {background:#161311;color:#EFE7DA;font:14px system-ui,-apple-system,'Segoe UI',sans-serif;margin:0;}
.castden-screen--studio > div {height:100vh !important;height:100dvh !important;}
</style><body>${html}</body></html>`, {waitUntil:'load'});
    await page.evaluate(() => window.scrollTo(0, 0));
    const help = page.getByRole('link', {name:'Help: user guide (opens in a new tab)'});
    const helpBox = await help.boundingBox();
    assert(helpBox && helpBox.y + helpBox.height <= page.viewportSize().height && helpBox.x + helpBox.width <= page.viewportSize().width,
      `${name}: Help must sit inside the bottom right corner of the page`);
    if (usesExamples) await page.waitForFunction(() => [...document.images].filter(image => {
      const box = image.getBoundingClientRect();
      return box.bottom > 0 && box.top < innerHeight && box.width > 0;
    }).every(image => image.complete && image.naturalWidth > 0), null, {timeout:20000});
    await page.evaluate(async () => {
      await document.fonts.ready;
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    });
    await page.screenshot({path:join(output,`${name}.png`),animations:'disabled'});
    execFileSync(args.python,[join(root,'tools/docs_capture/strip_png.py'),join(output,`${name}.png`)]);
    const bytes = await readFile(join(output,`${name}.png`));
    manifest.screenshots[`${name}.png`] = {sha256:createHash('sha256').update(bytes).digest('hex'),width:1440,height:1000,caption,source,
      source_sha256:createHash('sha256').update(await readFile(join(root,source))).digest('hex'),fixture:true};
    if (usesExamples) {
      assert(served.size > 0, `${name}: no example render was shown`);
      manifest.screenshots[`${name}.png`].example_renders = Object.fromEntries(await Promise.all([...served].sort().map(async file =>
        [file, createHash('sha256').update(await readFile(join(examples,file))).digest('hex')])));
    }
    evidence.push({file:`${name}.png`,text:(await page.locator('body').innerText()).slice(0,6000)});
    await page.close();
  }
  for (const [file, entry] of Object.entries(previous.screenshots))
    if (entry.captured_from && !manifest.screenshots[file] && existsSync(join(output,file))) manifest.screenshots[file] = entry;
  assert.equal(requests.length,0,'Capture attempted network requests');
  await writeFile(join(output,'manifest.json'),JSON.stringify(manifest,null,2)+'\n');
  await writeFile(join(temporary,'visible-text.json'),JSON.stringify(evidence,null,2)+'\n');
  console.log(JSON.stringify({screenshots:captures.length,networkRequests:requests.length,visibleTextEvidence:join(temporary,'visible-text.json')}));
} finally {
  if (browser) await browser.close();
                                                                              
  await rm(join(temporary,'fixture.cjs'),{force:true});
}
