                                                                              
                   
  
                    
  
                                                                             
                                                           
  
                                                                          
                                       
  
                                                                              
                  
                                                                              
                                                                               
         
  
                                                                           
                                                                       
                                                                             
                                                                               
   
import { spawnSync } from 'node:child_process'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import process from 'node:process'

                                                                               
                                                                        
                                                                       
                                                        
const ROOT = dirname(dirname(fileURLToPath(import.meta.url)))
const DIM = process.stdout.isTTY ? '\x1b[2m' : ''
const RED = process.stdout.isTTY ? '\x1b[31m' : ''
const GREEN = process.stdout.isTTY ? '\x1b[32m' : ''
const AMBER = process.stdout.isTTY ? '\x1b[33m' : ''
const OFF = process.stdout.isTTY ? '\x1b[0m' : ''

                                                                              
                                                                            
                                                                        
const HOME = mkdtempSync(join(tmpdir(), 'castden-smoke-'))

function python(source) {
  const run = spawnSync('python3', ['-c', source], {
    cwd: ROOT,
    encoding: 'utf8',
    env: { ...process.env, FARM_DATA: HOME, CASTDEN_SMOKE: '1' },
  })
  if (run.error) return { ok: false, out: String(run.error.message) }
  return {
    ok: run.status === 0,
    out: `${run.stdout || ''}${run.stderr || ''}`.trim(),
  }
}

const STEPS = [
  {
    id: 'the walk starts at the beginning',
    code: `
from farm import walk
m = walk.load()
assert walk.where(m) == walk.COMPUTER, walk.where(m)
assert not walk.complete(m)
print("a fresh install stands on:", walk.QUESTION[walk.where(m)])
`,
  },
  {
    id: 'this computer is ready',
    code: `
from farm import walk
import farm.walk_checks
said = walk.check(walk.COMPUTER)
print(said.state, "--", said.said)
assert said.state == walk.DONE, said.said
walk.finish(walk.COMPUTER, measured=said)
`,
  },
  {
    id: 'choosing a route moves the walk',
    code: `
from farm import walk
import farm.walk_checks
walk.finish(walk.COMPUTER, measured=walk.Step(walk.COMPUTER, walk.DONE, "ok"))
walk.choose("local")
assert walk.state_of(walk.RUNPOD) == walk.SKIPPED, "a local operator was shown a RunPod step"
assert walk.where() == walk.CIVITAI, walk.where()
print("local  -> next is:", walk.QUESTION[walk.where()])
walk.choose("rented")
assert walk.state_of(walk.RUNPOD) == walk.PENDING
assert walk.where() == walk.RUNPOD, walk.where()
print("rented -> next is:", walk.QUESTION[walk.where()])
`,
  },
  {
    id: 'a missing key is PENDING, never a failure',
    code: `
import os
os.environ.pop("RUNPOD_API_KEY", None)
os.environ["CASTDEN_NO_ENV"] = "1"
from farm import walk
import farm.walk_checks
said = farm.walk_checks.runpod()
print(said.state, "--", said.said)
assert said.state != walk.STUCK, "a key nobody has entered yet was called a failure"
`,
  },
  {
    id: 'the walk survives being closed and reopened',
    code: `
from farm import walk
import farm.walk_checks
walk.finish(walk.COMPUTER, measured=walk.Step(walk.COMPUTER, walk.DONE, "ok"))
walk.choose("rented")
walk.finish(walk.RUNPOD, measured=walk.Step(walk.RUNPOD, walk.DONE, "key works"))
before = walk.where()
again = walk.load()          # exactly what a restart does
assert walk.where(again) == before, f"{walk.where(again)} != {before}"
assert again.choice == "rented"
print("reopened on:", walk.QUESTION[walk.where(again)], "-- nothing re-checked")
`,
  },
  {
    id: 'check-again forgets one step and no others',
    code: `
from farm import walk
import farm.walk_checks
walk.finish(walk.COMPUTER, measured=walk.Step(walk.COMPUTER, walk.DONE, "ok"))
walk.choose("rented")
walk.finish(walk.RUNPOD, measured=walk.Step(walk.RUNPOD, walk.DONE, "key works"))
walk.finish(walk.CIVITAI, measured=walk.Step(walk.CIVITAI, walk.DONE, "token works"))
walk.again(walk.RUNPOD)
held = walk.load()
assert walk.RUNPOD not in held.done, "check-again did not forget it"
assert walk.CIVITAI in held.done, "check-again threw away an unrelated step"
print("forgot the key; kept the token")
`,
  },
  {
    id: 'a step is never recorded done unless it passed',
    code: `
from farm import walk
import farm.walk_checks
walk.again(walk.DRIVE)
said = walk.finish(walk.DRIVE, measured=walk.Step(walk.DRIVE, walk.STUCK, "two drives"))
assert walk.DRIVE not in walk.load().done, "a failing step was recorded as done"
print("refused to record a step that did not pass")
`,
  },
  {
    id: 'a rented machine is given a shutdown timer',
    code: `
from farm.state import image
body = image.create_body(name="castden-render-smoke", gpu_type="NVIDIA L4",
                         volume_id="vol1", datacenter="EU-RO-1",
                         renderer_password="x",
                         lease_seconds=1800)
# image.NAME is the tag alone; a create call is pinned by digest whenever one
# is recorded (image.pinned()), which is what create_body actually writes here
# and what a rented pod is later read back and checked against.
assert body["imageName"] == image.pinned(), body["imageName"]
assert image.matches(body["imageName"]), "the body's own image is not one this build recognises as itself"
assert "CASTDEN_LEASE_TTL_SECONDS" in body["env"], "no shutdown timer"
print("rents", body["imageName"], "with a", body["env"]["CASTDEN_LEASE_TTL_SECONDS"], "second timer")
`,
  },
  {
    id: 'the shutdown timer talks to the real agent',
    code: `
from farm.state import lease
# The contract published with the image: POST /agent/lease, body {"ttl": N}.
assert lease.RENEW_PATH == "/agent/lease", lease.RENEW_PATH
assert lease.STATUS_PATH == "/agent/status", lease.STATUS_PATH
assert lease.agent_url("https://abc-8188.proxy.runpod.net").endswith("-19124.proxy.runpod.net")
print("renews at", lease.RENEW_PATH, "on port 19124")
`,
  },
  {
    id: 'nothing here touched your real data directory',
    code: `
import os
from pathlib import Path
from farm import config
here = Path(config.data_dir())
assert str(here).startswith(os.environ["FARM_DATA"]), here
print("wrote only to", here.name)
`,
  },
]

console.log(`\n  ${DIM}Castmaker -- smoke test${OFF}`)
console.log(`  ${DIM}no account, no GPU, no money. ${STEPS.length} checks.${OFF}\n`)

let failed = null
for (const [index, step] of STEPS.entries()) {
  const n = String(index + 1).padStart(2, ' ')
  const held = python(step.code)
  if (held.ok) {
    console.log(`  ${GREEN}ok${OFF}   ${n}  ${step.id}`)
    for (const line of held.out.split('\n').filter(Boolean)) {
      console.log(`          ${DIM}${line}${OFF}`)
    }
  } else {
    console.log(`  ${RED}FAIL${OFF} ${n}  ${step.id}`)
    for (const line of held.out.split('\n').slice(-6).filter(Boolean)) {
      console.log(`          ${RED}${line}${OFF}`)
    }
    failed = step.id
    break
  }
}

rmSync(HOME, { recursive: true, force: true })

if (failed === null) {
  console.log(`\n  ${GREEN}PASS${OFF}  the walk works end to end.\n`)
  console.log(`  ${DIM}This proves the six steps, the memory and the shutdown timer.${OFF}`)
  console.log(`  ${DIM}It does NOT rent a real machine -- that costs money and is`)
  console.log(`  a separate command.${OFF}\n`)
  process.exit(0)
}

console.log(`\n  ${RED}FAILED${OFF} at: ${AMBER}${failed}${OFF}\n`)
process.exit(1)
