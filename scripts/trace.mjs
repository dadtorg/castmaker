                                                                      
  
                                                                              
                                                                         
                                                                          
  
                                                                              
                 
  
                                                                               
                             
  
                                                                                
                                                              
                                                                                
                                                                             
                                                                             
                                                                          
                                                                               
                                                                       
                                           
  
                                                                             
                                                                           
                                                                          
   
import { existsSync, rmSync, statSync, readFileSync } from 'node:fs'

import { tracePath, traceOn } from './lib/trace.mjs'

const asked = new Set(process.argv.slice(2))
const target = tracePath()

if (asked.has('--clear')) {
  for (const one of [target, `${target}.1`]) {
    if (existsSync(one)) rmSync(one)
  }
  process.stdout.write(
    `\n  Cleared. Reproduce the failure with tracing on:\n\n` +
    `      CASTDEN_TRACE=1 npm run dev\n\n` +
    `  Then run \`npm run trace\` again.\n\n`)
  process.exit(0)
}

if (!existsSync(target)) {
                                                                          
                                                                             
                                                                   
  process.stdout.write(
    `\n  No trace has been written yet.\n\n` +
    `      it would go to   ${target}\n` +
    `      tracing is       ${traceOn() ? 'ON in this shell' : 'off'}\n\n` +
    `  Turn it on, reproduce the failure, then run this again:\n\n` +
    `      CASTDEN_TRACE=1 npm run dev\n\n` +
    `  It records every request the browser made, every request the server\n` +
    `  answered, every step of any machine setup, and every error either half\n` +
    `  hit. Credentials are removed as it is written.\n\n`)
  process.exit(0)
}

const raw = readFileSync(target, 'utf8')
const lines = raw.split('\n').filter((one) => one !== '')

if (asked.has('--all')) {
  process.stdout.write(raw.endsWith('\n') ? raw : `${raw}\n`)
  process.exit(0)
}

                                                                            
                                                                              
                    
const tally = new Map()
let firstAt = ''
let lastAt = ''
for (const line of lines) {
  try {
    const one = JSON.parse(line)
    tally.set(one.kind, (tally.get(one.kind) ?? 0) + 1)
    if (firstAt === '') firstAt = String(one.at ?? '')
    lastAt = String(one.at ?? '')
  } catch {                                                                    }
}

const size = statSync(target).size
const ranked = [...tally.entries()].sort((a, b) => b[1] - a[1])

process.stdout.write(
  `\n  Castmaker -- trace\n\n` +
  `      file       ${target}\n` +
  `      size       ${(size / 1024).toFixed(1)} KB, ${lines.length} events\n` +
  `      from       ${firstAt}\n` +
  `      to         ${lastAt}\n\n` +
  `  What is in it:\n\n` +
  ranked.slice(0, 18).map(([kind, count]) =>
    `      ${String(count).padStart(6)}  ${kind}\n`).join('') +
  `\n  Send the whole file. It carries no credentials -- they are stripped as\n` +
  `  it is written, by shape and by value.\n\n` +
  `      npm run trace -- --all > castden-trace.txt\n\n` +
  `  The last 20 events:\n\n` +
  lines.slice(-20).map((one) => `      ${one.slice(0, 220)}\n`).join('') +
  `\n`)
