                                                                      
  
                                                             
                                                  
  
                                                                             
                                                                              
                       
  
                                                                       
                                          
  
                                                                                
                                        
                                                                                
                                                                                
                                                                                
                                                                             
                                                                           
                                                                           
  
                                                                                
                                                                              
  
                                                                                
                                                      
                                                                                
                                                                            
                                                                               
                                                                            
                                                                         
                                                                             
                                         
   
import { appendFileSync, mkdirSync, readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { homedir } from 'node:os'
import { join } from 'node:path'

import { ROOT } from './toolchain.mjs'

const RAW = String(process.env['CASTDEN_TRACE'] ?? '').trim().toLowerCase()
const ON = RAW !== '' && RAW !== '0' && RAW !== 'false' && RAW !== 'no'

let began = 0
let sequence = 0

                                                                                
                                                            
                                                                                
                                                                               
                                                                                
                                                                                
                                                                         
          
  
                                                                       
                                                                             
                                                                         
                                                                          
  
                                                                                
                                                                                
                                                
                                                                                 
const SHAPES = [
  [/\brpa_[A-Za-z0-9_]{8,}/g, 'rpa_<redacted>'],
  [/\bhf_[A-Za-z0-9_]{8,}/g, 'hf_<redacted>'],
  [/\bBearer\s+\S+/gi, 'Bearer <redacted>'],
  [/([?&](?:token|api_key|apikey|key)=)[^&\s"']+/gi, '$1<redacted>'],
  [/-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----/g,
   '<private key redacted>'],
  [/\b[0-9a-f]{32,}\b/g, '<redacted>'],
]

let values = null

                                                                   
  
                                                                             
                                                                          
                                                                                
   
function secrets() {
  if (values !== null) return values
  values = []
  try {
    const raw = readFileSync(join(ROOT, '.env'), 'utf8')
    for (const line of raw.split('\n')) {
      const at = line.indexOf('=')
      if (at < 1 || line.trimStart().startsWith('#')) continue
      const name = line.slice(0, at).trim().toUpperCase()
      if (!/KEY|TOKEN|SECRET|PASSWORD/.test(name)) continue
      const held = line.slice(at + 1).trim().replace(/^["']|["']$/g, '')
                                                                             
                                                                         
      if (held.length >= 8) values.push(held)
    }
                                                                      
    values.sort((a, b) => b.length - a.length)
  } catch {
                                                   
  }
  return values
}

                                                                     
export function scrub(text) {
  if (typeof text !== 'string' || text === '') return text
  let held = text
  try {
    for (const [pattern, replacement] of SHAPES) held = held.replace(pattern, replacement)
    for (const one of secrets()) {
      if (one && held.includes(one)) held = held.split(one).join('<redacted>')
    }
                                                                              
                                                                              
                                                                          
                                               
    const home = homedir()
    if (home && home !== '/') held = held.split(home).join('~')
  } catch {
    return '<unscrubbable>'
  }
  return held
}

                                                                  
function clean(value, depth = 0) {
  if (depth > 6) return '<deep>'
  if (value === null || value === undefined) return value
  if (typeof value === 'string') {
    const held = scrub(value)
    return held.length <= 4000 ? held : `${held.slice(0, 4000)}...<cut>`
  }
  if (typeof value === 'number' || typeof value === 'boolean') return value
  if (Array.isArray(value)) return value.slice(0, 80).map((one) => clean(one, depth + 1))
  if (typeof value === 'object') {
    const held = {}
    for (const [key, one] of Object.entries(value).slice(0, 80)) {
      held[key] = clean(one, depth + 1)
    }
    return held
  }
  return clean(String(value), depth + 1)
}

                                                                            
                                                                           
function dataDir() {
  const override = String(process.env['FARM_DATA'] ?? '').trim()
  if (override !== '') return override
  const home = homedir()
  if (process.platform === 'darwin') {
    return join(home, 'Library', 'Application Support', 'castden')
  }
  if (process.platform === 'win32') {
    const local = String(process.env['LOCALAPPDATA'] ?? '').trim()
    return join(local === '' ? join(home, 'AppData', 'Local') : local, 'castden')
  }
  const xdg = String(process.env['XDG_DATA_HOME'] ?? '').trim()
  return join(xdg === '' ? join(home, '.local', 'share') : xdg, 'castden')
}

export function tracePath() {
  const here = createHash('sha256').update(ROOT).digest('hex').slice(0, 10)
  return join(dataDir(), 'trace', `trace-${here}.ndjson`)
}

export function traceOn() {
  return ON
}

                                                                               
                                                                          
                                                              
export function note(kind, fields = {}) {
  if (!ON) return
  try {
    if (began === 0) began = Date.now()
    sequence += 1
    const record = {
      at: new Date().toISOString(),
      t: (Date.now() - began) / 1000,
      kind: `launcher.${kind}`,
      pid: process.pid,
      n: `L${sequence}`,
    }
                                                                       
                                                                            
    const reserved = new Set(['at', 't', 'kind', 'pid', 'n'])
    for (const [key, value] of Object.entries(fields)) {
      record[reserved.has(key) ? `${key}_` : key] = clean(value)
    }
    const line = JSON.stringify(record)
    const target = tracePath()
    mkdirSync(join(target, '..'), { recursive: true })
    appendFileSync(target, line + '\n', 'utf8')
  } catch {
                                                                      
  }
}

                                                                             
                                                                                  
export function announce() {
  if (!ON) return
  note('open', { argv: process.argv.slice(1), node: process.version,
                 platform: process.platform, root: ROOT })
  process.stdout.write(`\n  trace on -- ${tracePath()}\n`)
}
