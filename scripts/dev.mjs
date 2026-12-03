                                                                               
  
                  
  
                                                                         
                                                                            
         
  
                                                                           
                                                                         
                              
  
                                                                                
                                               
                                                                                
                                                                              
                                                                               
                                                                          
                                                                            
                                                                            
  
                                                                                
                                                 
                                                                                
                                                                            
                                                                            
                                                                         
                                                                           
                                                                        
                                     
  
                                                                            
                                                                              
                                                                           
                                                                             
                                
  
                                                                                
                                                      
                                                                                
                                                                            
                                                                              
                                                                      
                                                                            
                                                                             
                                                                           
   
import { existsSync } from 'node:fs'
import { join } from 'node:path'

import {
  findNpm,
  findPython,
  repaired,
  report,
  ROOT,
  Refusal,
  serverPackage,
  WEB,
  webDependencies,
} from './lib/toolchain.mjs'
import { together } from './lib/processes.mjs'
import { owner, pick } from './lib/ports.mjs'
import { announce, note, traceOn } from './lib/trace.mjs'

                                                                   
                                                                             
                                                                          
                                                                             
                                                                              
                                                                             
                                                                               
                                                            
                                                                             
                                                                               
                                                                           
                                                                            
                     

                                                                             
                                                                            
                                                                            
                                                                            
                    

                                                                          
                                                           
function outputIsGone(error) {
  const code = error && typeof error === 'object' ? error.code : ''
  return code === 'EPIPE' || code === 'EIO'
}

let deaf = false
for (const stream of [process.stdout, process.stderr]) {
  stream.on('error', (error) => {
    if (!outputIsGone(error)) throw error
    deaf = true
    note('output_gone', { code: error.code })
  })
}

for (const [event, what] of [
  ['uncaughtException', 'threw'],
  ['unhandledRejection', 'rejected'],
]) {
  process.on(event, (error) => {
    if (outputIsGone(error)) {
                                                                           
      deaf = true
      note('output_gone', { code: error.code, event })
      return
    }
    const said = error instanceof Error
      ? `${error.name}: ${error.message}`
      : String(error)
    note('crash', {
      event,
      message: said,
      stack: error instanceof Error ? String(error.stack ?? '') : '',
    })
    if (!deaf) process.stderr.write(
      `\n  The launcher ${what} and could not carry on.\n\n` +
      `      ${said}\n\n` +
      (error instanceof Error && error.stack
        ? String(error.stack).split('\n').slice(1, 6)
            .map((line) => `      ${line.trim()}\n`).join('') + '\n'
        : '') +
      (traceOn()
        ? ''
        : '  Run it again with tracing on and send what it writes:\n' +
          '      CASTDEN_TRACE=1 npm run dev\n\n'),
    )
    process.exitCode = 1
    process.exit()
  })
}

announce()

                                                                                
                                                                          
                                                                                
                                                                              
                                                                              
                                                                              
  
                                                                            
                                                                           
                                                                             
                                                                             
                                                                        
                                                                           
                                                         
  
                                                                              
                                                                            
                                                                         
                                            
   

                                                                               
                                                                           
                                                                        
                                                                               
                                  
const INTERFACE_PORT = 5273
const LIBRARY_PORT = 8421

                                                                              
                                                                            
                                                                              
                               
const SEARCH_SPAN = 100

                                                                            
  
                                                                              
                                                                             
                                                                            
                                                                          
                                                                       
  
                                                                     
  
                                             
                                                           
  
                                                                               
                                                                        
                                                                     
   
function asked(flag, variable, fallback) {
  const argv = process.argv.slice(2)
  let raw = ''
  const at = argv.indexOf(flag)
  if (at >= 0 && at + 1 < argv.length) raw = argv[at + 1]
  const joined = argv.find((one) => one.startsWith(`${flag}=`))
  if (raw === '' && joined !== undefined) raw = joined.slice(flag.length + 1)
  if (raw === '') raw = String(process.env[variable] ?? '').trim()
  if (raw === '') return fallback

  const held = Number(raw)
  if (!Number.isInteger(held) || held < 1 || held > 65535) {
    throw new Refusal(
      `${raw} is not a port. ${flag} takes a whole number from 1 to 65535.`,
      [
        'For example:',
        '    npm run dev -- --port 5500 --api 8600',
        '',
        'Left out entirely, the documented numbers are used:',
        `    the interface   ${INTERFACE_PORT}`,
        `    the library     ${LIBRARY_PORT}`,
      ],
    )
  }
  return held
}

                                                   
  
                                                                                
                                                                                
                                                                              
                                                                               
                                                                            
                                                                        
                                                                                 
function libraryCommand(python, port) {
  if (existsSync(join(ROOT, 'server', '__main__.py'))) {
    return [...python.args, '-m', 'server', '--port', String(port)]
  }
                                                                       
                                                                               
                                                                          
  return [...python.args, '-c',
          `from server import serve; serve(port=${port}, reload=False)`]
}

try {
  const python = findPython()
  serverPackage()
  const npm = findNpm()
  webDependencies()

                                                                        
                                                                             
                                                                           
                                                                              
                                                                     

                                                                              
                                                                               
                                                                  
  const chosen = {}
  const moved = []
  for (const [name, port, what] of [
    ['interface', asked('--port', 'CASTDEN_PORT', INTERFACE_PORT),
     'the interface'],
    ['library', asked('--api', 'CASTDEN_API_PORT', LIBRARY_PORT),
     'the library'],
  ]) {
                                                                       
                                                                              
                                                                            
                                                                           
                                                                             
                                        

                                                                             
                                                                            
                                                                        
                                                                               
                                                                            
                                                                            
                                                                            
                                                                               
                            

                                                                               
                                                                           
                                                                        
                                                                             
    const free = await pick(port, SEARCH_SPAN)
    if (free === null) {
                                                                              
                                                      
      const holders = []
      for (let one = port; one < port + SEARCH_SPAN && holders.length < 6; one += 1) {
        const who = owner(one)
        if (who !== null) holders.push(`${one}: ${who.name} (pid ${who.pid})`)
      }
      process.stdout.write(
        `\n  Every port from ${port} to ${port + SEARCH_SPAN - 1} is taken,\n` +
        `  so there is nowhere to put ${what}. Nothing was stopped. What is\n` +
        `  holding the first few:\n\n` +
        holders.map((one) => `      ${one}\n`).join('') +
        `\n  Stop one of those yourself, or choose somewhere else:\n` +
        `      npm run dev -- --port 5500 --api 8600\n\n`,
      )
      process.exitCode = 1
      process.exit()
    }
    chosen[name] = free
    if (free !== port) moved.push([port, free, what])
  }

  for (const [wanted, got, what] of moved) {
    const holder = owner(wanted)
    const who = holder === null
      ? 'Something else'
      : `${holder.name} (pid ${holder.pid})`
    process.stdout.write(
      `\n  ${who} holds port ${wanted}, so ${what} is on ${got} instead.\n` +
      '  Nothing was stopped.\n',
    )
  }

                                                                            
                                                                            
                                                                          
  if (repaired.length > 0) {
    note('repaired', { what: repaired })
    process.stdout.write(
      '\n  Put right before starting:\n' +
      repaired.map((one) => `      ${one}\n`).join(''))
  }

  process.stdout.write(
    '\n  Castmaker -- dev\n\n' +
      `      the interface   http://localhost:${chosen.interface}\n` +
      `      the library     http://127.0.0.1:${chosen.library}/api\n\n` +
      '  Open the first one when it says it is ready. Nothing here opens a\n' +
      '  browser for you. Ctrl-C stops both.\n\n',
  )

  note('ports', { interface: chosen.interface, library: chosen.library, moved })

  process.exitCode = await together([
    {
      label: 'server',
      command: python.command,
      args: libraryCommand(python, chosen.library),
      cwd: ROOT,
      env: { PYTHONUNBUFFERED: '1' },
    },
    {
      label: 'web   ',
      command: npm,
                                                                            
                                                                            
                                                                               
                                                                         
      args: ['run', 'dev', '--', '--port', String(chosen.interface)],
      cwd: WEB,
      env: { CASTDEN_LIBRARY_PORT: String(chosen.library) },
                                                                               
                                                                              
                                                
      shell: process.platform === 'win32',
    },
  ])
} catch (error) {
  if (!(error instanceof Refusal)) throw error
                                                                               
                                                                             
                                                                        
                      
  note('refused', { message: error.message })
  report(error)
  process.exitCode = 1
}
