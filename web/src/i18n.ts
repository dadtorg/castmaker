                                                                     
  
                                                 
                                                     
                                                                                 
  
                                                                               
  
                                                                               
                                                                            
  
                                                                              
                                               
                                                                              
                                                                                
                                                                              
                                                                            
                                                                               
                                 
  
                                                                               
                                                                            
                                                                                
                                                                              
                                                                       
  
                                                                              
                                                          
                                                                              
                                                                        
                                                                                
                                                                               
                        
  
                                                                           
                                                                              
                                                                           
                                                                               
                                                                            
                                                                              
                           
  
                                                                            
                                                                                
                                       
   

                                                                               
                                                                      
                                         
  
                                                                            
                                                                          
                                                                            
                                                                            
                                                                               
                                                    
                                                                      
   
let core: Readonly<Record<string, string>> = Object.freeze(
  Object.create(null) as Record<string, string>,
)

                                                     
  
                                                                             
                                                                          
                                                                              
                                                                               
                                       
   
export function installCore(table: Record<string, string>): void {
                                                                            
                                                                         
                                                                     
  core = Object.freeze(
    Object.assign(Object.create(null) as Record<string, string>, table),
  )
}

                                                                   
export function t(key: string): string {
  const found = core[key]
                                                                          
                                                                         
                                                                          
                            
  if (found === undefined || found === '') return key
  return found
}

                                                                              
                                                                           
                                              
export function installedKeys(): string[] {
  return Object.keys(core).sort()
}
