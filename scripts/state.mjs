                                                                            
  
                                                           
                                                                         
                                                                   
                                            
  
                                                                            
                                                                    
  
                                                                               
                                                               
   
import { findPython, report, ROOT, Refusal, serverPackage } from './lib/toolchain.mjs'
import { once } from './lib/processes.mjs'

try {
  const python = findPython()
  serverPackage()
  process.exitCode = await once({
    label: 'state',
    command: python.command,
    args: [...python.args, '-m', 'farm.state', ...process.argv.slice(2)],
    cwd: ROOT,
    env: { PYTHONUNBUFFERED: '1' },
  })
} catch (error) {
  if (!(error instanceof Refusal)) throw error
  report(error)
  process.exitCode = 1
}
