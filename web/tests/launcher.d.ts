                                                                                  
  
                                                                        
                          
  
                                                            
  
                                                                              
                                        
                                                                              
                                                                              
                                                                         
                                                                              
                                                                             
                                                         
  
                                                                              
                                                                       
                                                           
   
declare module '*/scripts/lib/trace.mjs' {
                                                                       
  export function scrub(text: string): string
}

declare module '*/scripts/lib/toolchain.mjs' {
                                                                             
                                                  
  export class Refusal extends Error {
    remedy: string[]
  }
                                                                              
                                                                               
                                                                         
                                                             
  export function webDependencies(
    web?: string, options?: { mend?: boolean }): void
                                                                         
  export const repaired: string[]
}
