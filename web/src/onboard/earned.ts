                                                                             
  
                                                                
  
                                                                            
                                                                           
               
  
                                                                       
                                                                              
                                      
  
                                                                              
                                                           
                                                                              
                                                                          
                                                                            
                                                                             
                                                                             
                                                                             
                                    
  
                                                                              
                                   
                                                                              
                                                                             
                                                                       
                                                                              
                                                                           
                                                                         
                         
   
import type { Ladder, Stage } from './wire.ts'

                                                                  
  
                                                                
   
export function branchChosen(stage: Stage): boolean {
  return stage.modes.length === 0 || stage.mode !== ''
}

                                          
  
                                                                              
                                                                             
                                       
   
export function asked(stage: Stage) {
  return stage.fields.filter((one) => !one.optional)
}

                                                 
  
                                                                          
                                                                              
                                                                        
                                                                              
                                                            
                                                               
  
                                                                             
                                                              
   
export function verdictEarned(stage: Stage, acted: boolean): boolean {
  if (!branchChosen(stage)) return false
                                                                                
                                                                               
                                                                            
                                                                             
                                                                           
                                                                               
                                                 
  if (isSettled(stage)) return true
  const rows = asked(stage)
  const untouched = rows.length > 0
    && rows.every((one) => one.state === 'not set' && one.value === '')
  return !untouched || acted
}

                                                                   
  
                                                                              
                                                                                
                                                                            
                             
   
export function isSettled(stage: Stage | undefined): boolean {
  return stage !== undefined && (stage.state === 'done' || stage.state === 'degraded')
}

export function everyStageDone(ladder: Pick<Ladder, 'stages' | 'complete' | 'writer_tested'>): boolean {
  const writer = ladder.stages.some((one) => one.id === 'writer')
  return ladder.complete === true && (!writer || ladder.writer_tested === true)
}

export function studioOffered(stages: Stage[], entry?: 'writer'): boolean {
  if (entry === 'writer') return true
  return ['renderer', 'first'].some((id) => isSettled(stages.find((one) => one.id === id)))
}
