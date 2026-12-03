                                                                           
  
                    
                                      
  
                                                                        
                                                                         
                                
  
                                                                             
                                                                         
                                                                        
                                                                              
             
   
import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'
import { BootstrapError, main, requireNode } from './lib/bootstrap.mjs'

                                                                
                                                                            
                                                                            
                                                                            
                                                                        
                                                     
export async function run(argv, { requireNode: check = requireNode, managedSetup, main: runMain = main, log = console.error } = {}) {
  if (argv[0] === 'runpod') {
    try {
                                                                          
                                                                          
                                                                      
      check()
      const install = managedSetup ?? (await import('./managed-setup.mjs')).managedSetup
      return await install(argv.slice(1))
    } catch (error) {
      if (error instanceof BootstrapError) {
                                                                          
                                                                 
        log(`\nCastmaker: ${error.message}\n`)
      } else {
        const said = error?.message ?? String(error)
        log(`\n${said}\nRun npm run setup again. If this keeps happening, include this message in a report.\n`)
      }
      return 1
    }
  }
  return await runMain('setup', argv)
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.exitCode = await run(process.argv.slice(2))
}
