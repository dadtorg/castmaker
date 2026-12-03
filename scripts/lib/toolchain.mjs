                                                                                  
  
                                                                                 
                                                                       
                                                                      
                                                                                  
                                                                                    
  
                                                                               
                                                                               
      
  
                                                                             
                                                                             
                                                                             
                                                                             
                                                           
  
                                                                                
                                                                                  
                                                                                
                                                                               
                                                                                
                                                                                
                                                                             
                    
  
                                                                         
                                                                        
                                                                              
                        
                                                                                
                                                        
   
import { spawnSync } from 'node:child_process'
import { accessSync, chmodSync, constants, existsSync, readdirSync, statSync }
  from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

export const ROOT = dirname(dirname(dirname(fileURLToPath(import.meta.url))))

                                                                                
                                                                           
                                                 
const PYTHON_FLOOR = '(3, 11)'
const PROBE =
  `import sys; raise SystemExit(0 if sys.version_info >= ${PYTHON_FLOOR} else 1)`

const CANDIDATES = [
  { command: 'python3', args: [] },
  { command: 'python', args: [] },
  { command: 'py', args: ['-3'] },
]

const WINDOWS = process.platform === 'win32'

                                                                               
                                                                           
                                           
export class Refusal extends Error {
  constructor(headline, remedy) {
    super(headline)
    this.name = 'Refusal'
    this.headline = headline
    this.remedy = remedy
  }
}

                                                                               
                                                 
export function report(refusal) {
  const lines = ['', `  ${refusal.headline}`, '']
  for (const line of refusal.remedy) lines.push(`      ${line}`)
  lines.push('')
  process.stderr.write(lines.join('\n') + '\n')
}

                                                                               
                                                                          
                                                                               
                                                                                
                                                           
export function runsCleanly(command, args, { shell = false } = {}) {
  const call = shell ? [[command, ...args].join(' '), []] : [command, args]
  const options = { stdio: 'ignore', shell, windowsHide: true }
  const result = spawnSync(call[0], call[1], options)
  return result.error === undefined && result.status === 0
}

export function findPython() {
  for (const candidate of CANDIDATES) {
    const argv = [...candidate.args, '-c', PROBE]
    if (runsCleanly(candidate.command, argv)) return candidate
  }
  throw new Refusal(
    'No Python 3.11 or newer was found, and everything here runs on one.',
    [
      'Tried, in this order: python3, python, py -3. Either none of them is',
      'there, or the one that is, is older than 3.11.',
      '',
      'Install it and open a new terminal so PATH is picked up:',
      '    https://www.python.org/downloads/',
      ...(WINDOWS
        ? [
            '',
            'On Windows, `python` may already exist as a Microsoft Store alias',
            'that opens the Store instead of running anything. That stub is not',
            'an interpreter. Turn it off in Settings > Apps > Advanced app',
            'settings > App execution aliases, or install Python itself.',
          ]
        : []),
    ],
  )
}

                                                                              
                                                                               
                                                                            
                                                                                
                                                                              
                                                                            
                                                                               
                                                                      
                                                                              
                                                                            
                         
export function findNpm() {
  const command = WINDOWS ? 'npm.cmd' : 'npm'
  if (runsCleanly(command, ['--version'], { shell: WINDOWS })) return command
  throw new Refusal(
    'npm is not on PATH, so the browser application cannot be started or built.',
    [
      'Install Node, which brings npm with it, then run this again:',
      '    https://nodejs.org/',
      '',
      'Only the browser application needs it. The server and the checks run',
      'on Python alone.',
    ],
  )
}

export const WEB = join(ROOT, 'web')

                                                               
  
                                                                             
                                                                              
                                                                          
                                                                        
                                                                             
                          
  
                                                                            
                                                                              
                                                                    
                                                                               
                                                             
  
                                                                             
                                                                              
                                                           
function nativeBinariesMatchThisMachine(web = WEB) {
  const want = `${process.platform}-${process.arch}`
  for (const scope of ['@esbuild', '@rollup']) {
    const where = join(web, 'node_modules', scope)
    if (!existsSync(where)) continue
    let held
    try {
      held = readdirSync(where).filter((one) => !one.startsWith('.'))
    } catch {
      continue
    }
                                                                            
                                                             
    if (held.length === 0) continue
    if (held.some((one) => one.includes(want))) continue
    throw new Refusal(
      `web/node_modules/${scope} holds ${held.join(', ')}, which `
      + `${held.length === 1 ? 'is' : 'are'} not built for this computer `
      + `(${want}).`,
      [
        'These are compiled, per-platform packages. A file-sync client',
        '(Dropbox, iCloud Drive, OneDrive) copied another machine\'s into this',
        'checkout, and nothing that loads them can say so -- it fails with a',
        'module-resolution stack that suggests deleting the lockfile, which is',
        'tracked and is not the problem.',
        '',
        'Rebuild them for this machine:',
        `    rm -rf ${join(web, 'node_modules')}`,
        '    npm run setup',
        '',
        'Then exclude web/node_modules from that sync client. It is rebuildable',
        'and syncing it can only ever break it.',
      ],
    )
  }
}

                                                       
  
                                                                          
                                                                             
                                                                           
                                                     
export const repaired = []

                                                                          
  
                                                                             
                                                                          
                                                                           
                                                                      
  
                                                                        
                                                                              
                                                                              
                                                                              
               
   
function restoreExecutableBits(where) {
  let mended = 0
  try {
    for (const name of readdirSync(where)) {
      const one = join(where, name)
      try {
        accessSync(one, constants.X_OK)
      } catch {
                                                                            
                                                                  
        const mode = statSync(one).mode
        chmodSync(one, mode | 0o111)
        mended += 1
      }
    }
  } catch {
    return 0
  }
  return mended
}

                                                                           
                                                   
  
                                                                      
                                                             
export function webDependencies(web = WEB, { mend = true } = {}) {
  if (!existsSync(join(web, 'node_modules'))) {
    throw new Refusal(
      'web/node_modules is not there, so the browser application has no toolchain.',
      ['Install it:', '    npm run setup'],
    )
  }
                                                                              
                                                                    
                                                                               
                                                                        
                                                                        
                                                                               
                                                                               
                                                                   

                                                                             
                                                                              
                                                                             
                                                                               
              
  nativeBinariesMatchThisMachine(web)
  const vite = join(web, 'node_modules', '.bin', 'vite')
  if (!existsSync(vite)) return
  try {
    accessSync(vite, constants.X_OK)
  } catch {
    const bin = join(web, 'node_modules', '.bin')
    const mended = mend ? restoreExecutableBits(bin) : 0
    if (mended > 0) {
                                                                              
                                                                               
                          
      try {
        accessSync(vite, constants.X_OK)
        repaired.push(
          `restored the executable bit on ${mended} file` +
          `${mended === 1 ? '' : 's'} in web/node_modules/.bin -- a file-sync` +
          ' client had removed it')
        return
      } catch {                                                         }
    }
    throw new Refusal(
      'web/node_modules/.bin/vite is there but is not executable, so the '
      + 'interface cannot be started.',
      [
        'A file-sync client (Dropbox, iCloud Drive, OneDrive) replicates these',
        'files without their executable bit. Nothing is wrong with the install.',
        '',
        'Put it back:',
        `    chmod +x ${join(web, 'node_modules', '.bin')}/*`,
        '',
        'If it keeps happening, exclude web/node_modules from that client --',
        'it is rebuildable and does not need syncing.',
      ],
    )
  }
}

                                                                              
                                                                           
                                                                           
export function serverPackage() {
  const initFile = join(ROOT, 'server', '__init__.py')
  if (existsSync(initFile)) return
  throw new Refusal(
    'server/__init__.py is not there, so there is no library to start.',
    [
      `Expected ${initFile}.`,
      '',
      'The browser application can still be run on its own against a server',
      'started elsewhere:',
      '    npm --prefix web run dev',
    ],
  )
}
