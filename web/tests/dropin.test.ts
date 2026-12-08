                                                                        
  
                                           
  
                                                                               
                                                                        
                                                                             
                                                                           
                                                                         
                                                                 
                                                                           
   
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const dropIn = readFileSync(new URL('../src/catalog/components/DropIn.tsx', import.meta.url), 'utf8')
const app = readFileSync(new URL('../src/catalog/App.tsx', import.meta.url), 'utf8')

test('a dropped file opens the panel pre-filled, and a second drop replaces it', () => {
                                                                    
  for (const kind of ['dragenter', 'dragleave', 'dragover', 'drop']) {
    assert.match(dropIn, new RegExp(`addEventListener\\('${kind}', `), `window must listen for ${kind}`)
  }
  assert.match(dropIn, /const carriesFile = \(e: DragEvent\) => Array\.from\(e\.dataTransfer\?\.types \?\? \[\]\)\.includes\('Files'\)/)
                                                                 
  const drop = dropIn.match(/const drop = \(e: DragEvent\) => \{[\s\S]*?\n {8}\};/)
  assert.ok(drop, 'the drop handler must exist')
  assert.match(drop![0], /if \(!carriesFile\(e\)\)\s*\n\s*return;/)
  assert.match(drop![0], /setDropped\(\(current\) => \(\{ text, n: current\.n \+ 1 \}\)\);/,
    'each drop must bump n, which the panel keys on to remount with the new document')
  assert.match(drop![0], /setOpen\(true\);/)
                                                                              
  assert.match(dropIn, /<DropInPanel key=\{dropped\.n\} initialText=\{dropped\.text\}/,
    'the panel must be keyed on the drop counter so a second drop replaces the first rather than appending to it')
})

test('a drag that carries no file is ignored, and a non-.json/.txt file is refused without opening the panel', () => {
  const drop = dropIn.match(/const drop = \(e: DragEvent\) => \{[\s\S]*?\n {8}\};/)![0]
  assert.match(drop, /if \(!\/\\\.\(json\|txt\)\$\/i\.test\(file\.name\)\)\s*\{\s*\n\s*flash\(t\('dropin\.nothing'\)\);\s*\n\s*return;\s*\n\s*\}/,
    'a file of the wrong type must be refused before setOpen is reached')
                                                               
  const refusalAt = drop.indexOf("flash(t('dropin.nothing'))")
  const openAt = drop.indexOf('setOpen(true)')
  assert.ok(refusalAt > -1 && openAt > refusalAt,
    'the wrong-type refusal must run, and return, before the panel is asked to open')
  for (const kind of ['enter', 'leave', 'over']) {
    assert.match(dropIn, new RegExp(`const ${kind} = \\(e: DragEvent\\) => \\{\\s*\\n\\s*if \\(!carriesFile\\(e\\)`),
      `${kind} must step aside for a drag that carries no file`)
  }
                                                                
  assert.match(drop, /if \(e\.defaultPrevented\)\s*\n\s*return;/)
})

test('a set that arrives with its shot list opens the duplicate step, and closing it keeps the imported set', () => {
                                                                             
                                                                  
  assert.match(dropIn, /result\?\.next === 'duplicate' && result\.created\?\.scene_id/)
  const apply = dropIn.match(/const apply = async \(\) => \{[\s\S]*?\n {4}\};/)![0]
  assert.match(apply, /onDuplicate\(result\.created\.scene_id, result\.created\.card_id\);/)

                                                                     
                                                                
  assert.match(dropIn, /<CreateFromDialog scene=\{duplicateOf\} initialMode="duplicate"/)

                                                                     
                                                                       
  const onClose = dropIn.match(/onClose=\{\(\) => \{[\s\S]*?navigate\(\{[\s\S]*?\}, t\('dropin\.title'\)\);\s*\n\s*\}\}/)
  assert.ok(onClose, 'CreateFromDialog onClose must be wired')
  assert.doesNotMatch(onClose![0], /api\.del\(/, 'closing the duplicate step must keep the imported set on the board')

  const onCreated = dropIn.match(/onCreated=\{\(created: Created, kind\) => \{[\s\S]*?\n {12}\}\}/)![0]
  assert.match(onCreated, /void action\(\(\) => api\.del\(`\/api\/scenes\/\$\{source\.id\}`\)\);/,
    'the original imported scene is archived once the duplicate exists, so the board never carries both')
})

test('cast_picks and bring_shots travel on both the read and the apply call, and the shot preview walks each cast member', () => {
  assert.match(dropIn, /text: body, category: store\.cat, wearer_id: wearerIds\[0\] \?\? null, wearer_ids: wearerIds,\s*\n\s*cast_picks: picks, bring_shots: bringShots,/,
    'the read call must resend the picks and every wearer so the preview reflects them')
  assert.match(dropIn, /text: text\.trim\(\), category: store\.cat,\s*\n\s*wearer_id: wearerIds\[0\] \?\? null, wearer_ids: wearerIds, and_render: andRender,\s*\n\s*cast_picks: picks, bring_shots: bringShots,/,
    'the apply call must send exactly what the last preview was read against')
  assert.match(dropIn, /creates\?\.scene\?\.shots_in_file/)
  assert.match(dropIn, /Tick on=\{bringShots\} label=\{t\('dropin\.bring_shots'\)\}/)
  assert.match(dropIn, /member\.carried \? \(<Line key=\{member\.position\} label=\{member\.name \|\| t\('wall\.unnamed'\)\} value=\{t\('dropin\.carried'\)\}\/>\)/,
    'a cast member already carried by the file is shown, not asked for')
  assert.match(dropIn, /t\('dropin\.plays', \{ name: member\.name \|\| t\('wall\.unnamed'\) \}\)/,
    'a cast member not yet resolved is asked who plays them')
})

test('DropOutCTA is explicit per surface; no global floating button remains mounted', () => {
  assert.match(dropIn, /export function DropOutCTA\(\{ context, style \}: \{/)
  assert.doesNotMatch(dropIn, /export function DropOutButton/, 'the inferred global button must be gone, not just unused')
  assert.doesNotMatch(dropIn, /function useOutContext\(/, 'context is passed explicitly by each caller now')
  assert.doesNotMatch(app, /DropOutButton/, 'App.tsx must not import or mount the removed global button')
  for (const [file, contextArg] of [
    ['CardView.tsx', "context={{ kind: 'card', cardId: card.id }}"],
    ['SceneDrawer.tsx', "{ kind: 'scene', sceneId: scene.id }"],
    ['SetView.tsx', "context={{ kind: 'scene', sceneId: scene.id }}"],
  ] as const) {
    const source = readFileSync(new URL(`../src/catalog/components/${file}`, import.meta.url), 'utf8')
    assert.match(source, /DropOutCTA/, `${file} must mount DropOutCTA`)
    assert.ok(source.includes(contextArg), `${file} must pass its own subject explicitly: ${contextArg}`)
  }
})
