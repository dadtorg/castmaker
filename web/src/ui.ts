                                                                 
  
                                                                   
  
                                                                              
                                                         
  
                                                  
  
                                                                              
                                                        
                                                                              
                                                                               
                                                                                
                                                                          
                                                                                
                                                                              
                  
  
                                                                            
                                  
   
import type { CSSProperties } from 'react'

export const mono = "ui-monospace, 'SF Mono', Menlo, Consolas, monospace"
export const sans = "system-ui, -apple-system, 'Segoe UI', sans-serif"
export const serif = "'Iowan Old Style', Georgia, 'Times New Roman', serif"

                                                                              
                                                                            
                                                                 
export const GROUND = '#161311'
export const CREAM = '#EFE7DA'

                                                                             
                                                                           
                                                                                 
export const cream = (alpha: number): string => `rgba(239, 231, 218, ${alpha})`

                                                                               
                                                                                 
export const label: CSSProperties = {
  font: `10px ${mono}`,
  letterSpacing: '.2em',
  textTransform: 'uppercase',
}

                                                                            
                                                                   
export const ghostBtn: CSSProperties = {
  font: `600 11px ${mono}`,
  letterSpacing: '.16em',
  textTransform: 'uppercase',
  padding: '9px 16px',
  borderRadius: 99,
  background: 'transparent',
  cursor: 'pointer',
}

                                                                           
                                            
export const focusRing = '0 0 0 3px rgba(239, 231, 218, .22)'
