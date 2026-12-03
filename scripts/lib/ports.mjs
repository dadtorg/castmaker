                                                                                  
  
                                                      
                                                                            
                                                                          
  
                                                                             
                
  
                                                                              
                                    
  
                                                                                
                                                               
                                                                                
                                                                               
                                                                                
                                                                               
                                       
  
                                                                           
                                                                              
                                                                           
                                                                             
                                    
  
                                                                                
                                            
                                                                                
                                                                              
                                                                              
                                                                            
                                                            
  
                                                                            
                                                                               
                                                         
  
                                                                                
                                      
                                                                                
                                                                              
                                                                             
                                                                          
                                                                          
                                                                            
                                                                           
                                                                    
   
import { createServer } from 'node:net'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'

                                                                           
                                                                
const LOOPBACK = ['127.0.0.1', '::1']

                                                                           
  
                                                                              
                                                                           
                                                                          
export async function held(port) {
  const taken = []
  for (const host of LOOPBACK) {
    const free = await new Promise((resolve) => {
      const probe = createServer()
      probe.once('error', (error) => {
                                                                               
                                                                               
                                          
        resolve(error.code === 'EAFNOSUPPORT' || error.code === 'EADDRNOTAVAIL')
      })
      probe.once('listening', () => probe.close(() => resolve(true)))
      probe.listen(port, host)
    })
    if (!free) taken.push(host)
  }
  return taken
}

                                                                           
  
                                                                              
                                                                                
                                                         
   
export function owner(port) {
  try {
    if (process.platform === 'win32') {
      const table = execFileSync('netstat', ['-ano'], { encoding: 'utf8' })
      for (const line of table.split(/\r?\n/)) {
        const columns = line.trim().split(/\s+/)
        if (columns.length < 5 || columns[3] !== 'LISTENING') continue
        if (!endsWithPort(columns[1], port)) continue
        const pid = Number(columns[4])
        if (!Number.isInteger(pid) || pid <= 0) continue
        return { pid, name: windowsName(pid) }
      }
      return null
    }
    const found = execFileSync('lsof', ['-nP', `-iTCP:${port}`, '-sTCP:LISTEN', '-t'], {
      encoding: 'utf8',
    }).trim().split(/\s+/)[0]
    const pid = Number(found)
    if (!Number.isInteger(pid) || pid <= 0) return null
    return { pid, name: posixName(pid) }
  } catch {
    return null
  }
}

function endsWithPort(address, port) {
  const at = address.lastIndexOf(':')
  return at !== -1 && address.slice(at + 1) === String(port)
}

function windowsName(pid) {
  try {
    const row = execFileSync('tasklist', ['/FI', `PID eq ${pid}`, '/FO', 'CSV', '/NH'], {
      encoding: 'utf8',
    })
    return row.split(',')[0]?.replace(/"/g, '').trim() || 'unknown'
  } catch {
    return 'unknown'
  }
}

function posixName(pid) {
  try {
    return execFileSync('ps', ['-p', String(pid), '-o', 'comm='], { encoding: 'utf8' }).trim()
      || 'unknown'
  } catch {
    return 'unknown'
  }
}

/*                                                                             
          
  
    MOVE, DO NOT RECLAIM                                                      
                                                                              
                                                                              
                                                                           
                                                                         
                                                                           
                                                                               
                                 
  
                                                                              
                                                                    
 */
                                                                        
                                                               
  
                                                                               
                                                                                
                                                                                
                                                                                
                                                                             
                                                                              
                                                                             
                                                   
  
                                                                              
                                                                          
                                                       
   
export function orphan(port, root) {
  if (process.platform === 'win32') return null
  const holder = owner(port)
  if (holder === null) return null
  try {
    const line = execFileSync(
      'ps', ['-p', String(holder.pid), '-o', 'ppid=,command='],
      { encoding: 'utf8' }).trim()
    const [parent] = line.split(/\s+/, 1)
                                                
    if (Number(parent) !== 1) return null
                                                                        
                                                                         
                                                                            
                                                                             
                                                                             
                                                                              
                                                       

                                                                          
                                                                           
                                                        
    const isServer = line.includes('from server import serve')
    const isInterface = /[/\\]vite[/\\]bin[/\\]vite\.js|\bvite\b/.test(line)
    if (!isServer && !isInterface) return null
                                                                        
                                                                       
                                                                               
    const where = execFileSync(
      'lsof', ['-a', '-p', String(holder.pid), '-d', 'cwd', '-Fn'],
      { encoding: 'utf8' })
      .split('\n').find((one) => one.startsWith('n'))
    if (where === undefined) return null
    const cwd = where.slice(1)
    const mine = isServer ? [root] : [join(root, 'web'), root]
    if (!mine.includes(cwd)) return null
    return { pid: holder.pid, port }
  } catch {
    return null
  }
}

export async function pick(preferred, span = 20) {
  for (let port = preferred; port < preferred + span; port += 1) {
    if ((await held(port)).length === 0) return port
  }
  return null
}
