                                                                                   
  
                                                           
                                                                                       
                                                         
  
                                                                              
      
  
                                                                               
                                                                             
                                                                      
                                                 
  
                                                                                
                                                               
                                                                                
                                                                              
                                                                                
                                                                              
                                                                               
                                                                              
  
                                                                             
                                                                            
                                                                               
                                                                                
                                                                              
                                        
   
import { spawn, spawnSync } from 'node:child_process'

import { note, traceOn } from './trace.mjs'

const WINDOWS = process.platform === 'win32'

                                                                            
                                                                            
                                                            
const LAST_LINES = 40

                                                                        
  
                                                                           
                                                                          
                                                                           
                                                                            
                                                                              
                                                                              
                                                                                
                  
function invocation(spec) {
  if (!spec.shell) return [spec.command, spec.args]
  return [[spec.command, ...spec.args].join(' '), []]
}

function launch(spec, stdio) {
  const [command, args] = invocation(spec)
  return spawn(command, args, {
    cwd: spec.cwd,
    env: { ...process.env, ...(spec.env ?? {}) },
    stdio,
    shell: spec.shell ?? false,
    detached: !WINDOWS,
    windowsHide: true,
  })
}

                                                                              
                                                                                    
export function stop(child) {
  if (child.exitCode !== null || child.signalCode !== null) return
  if (WINDOWS) {
    spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], {
      stdio: 'ignore',
      windowsHide: true,
    })
    return
  }
  try {
    process.kill(-child.pid, 'SIGTERM')
  } catch {
                                                                           
  }
}

function failedToStart(spec, error) {
  process.stderr.write(
    `\n  ${spec.label} could not be started: ${spec.command} -- ${error.message}\n\n`,
  )
}

                                                                                
                                                                           
                                                                              
                                                 
export function once(spec) {
  return new Promise((resolve) => {
    const [command, args] = invocation(spec)
    const child = spawn(command, args, {
      cwd: spec.cwd,
      env: { ...process.env, ...(spec.env ?? {}) },
      stdio: 'inherit',
      shell: spec.shell ?? false,
      windowsHide: true,
    })
    child.on('error', (error) => {
      failedToStart(spec, error)
      resolve(127)
    })
    child.on('close', (code, signal) => resolve(signal ? 128 : (code ?? 1)))
  })
}

                                                                                
                                                                              
                                                                      
function prefixed(stream, label, sink, keep, which) {
  let held = ''
  stream.setEncoding('utf8')
  const line_ = (line) => {
    sink.write(`  ${label} | ${line}\n`)
                                                                               
                                                                           
                                                                             
                                                                               
                                                                            
                                                                           
    keep.push(line)
    if (keep.length > LAST_LINES) keep.shift()
    if (traceOn()) note('child.output', { label: label.trim(), which, line })
  }
  stream.on('data', (chunk) => {
    held += chunk
    const lines = held.split('\n')
    held = lines.pop() ?? ''
    for (const line of lines) line_(line)
  })
  stream.on('end', () => {
    if (held) line_(held)
  })
                                                                          
                                                                            
                                                                        
                                                                             
                                                                             
                                                             
  stream.on('error', (error) => {
    sink.write(`  ${label} | (its output stopped: ${error.message})\n`)
    note('child.stream_error', { label: label.trim(), which,
                                 message: error.message })
  })
}

                                                                           
                                             
  
                                                                               
                                                                              
                                                                         
                                                                            
                                                                    
export function together(specs) {
  return new Promise((resolve) => {
    let settled = false
    let interrupted = false
    const children = []

    const stopAll = () => {
      for (const child of children) stop(child)
    }

    const finish = (code) => {
      if (settled) return
      settled = true
      stopAll()
      resolve(code)
    }

    for (const spec of specs) {
      const child = launch(spec, ['ignore', 'pipe', 'pipe'])
      children.push(child)
      const tail = []
      note('child.start', { label: spec.label.trim(), command: spec.command,
                            args: spec.args, cwd: spec.cwd, pid: child.pid })
      prefixed(child.stdout, spec.label, process.stdout, tail, 'stdout')
      prefixed(child.stderr, spec.label, process.stderr, tail, 'stderr')
      child.on('error', (error) => {
        note('child.failed_to_start', { label: spec.label.trim(),
                                        message: error.message })
        failedToStart(spec, error)
        finish(127)
      })
      child.on('close', (code, signal) => {
        note('child.exit', { label: spec.label.trim(), code, signal,
                             interrupted, settled })
        if (interrupted) return finish(130)
                                                                              
                                                                          
                                                                          
                                                                            
        if (settled) return
        const reported = signal ? 128 : (code ?? 1)
                                                                            
                                                                               
                                                                            
                                                                              
                                                                          
        const said = tail.length === 0
          ? '  It printed nothing at all before it stopped.\n'
          : `  The last of what it said:\n\n` +
            tail.map((line) => `      ${line}\n`).join('')
        process.stdout.write(
          `\n  ${spec.label} stopped (${signal ? signal : `exit ${reported}`}).` +
            ' Stopping the rest.\n\n' + said +
            (traceOn()
              ? '\n'
              : '\n  For everything either half did, run it again with\n' +
                '  tracing on:  CASTDEN_TRACE=1 npm run dev\n\n'),
        )
        finish(reported === 0 ? 1 : reported)
      })
    }

                                                                    
                                                                             
                                                                           
                                                                               
                                                                            
                                                                               
                                                                            
                                                                               
                     
    for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP', 'SIGQUIT']) {
      process.on(signal, () => {
        interrupted = true
        finish(130)
      })
    }

                                                                              
                                                                            
                             
    process.on('exit', stopAll)
  })
}
