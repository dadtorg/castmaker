                                                                    
  
                                                               
  
                                                                           
                                                                               
                     
  
                                                                       
  
                                                                              
                                                     
                                                                              
                                                                            
                                                                            
                                                                             
                                                                     
  
                                                                          
                                                                               
                                                
  
                                                                              
                                                      
                                                                              
                                                                       
                                                                        
                                                                             
                                                                               
                                                              
  
                                                                              
                                                                               
                                      
   

                
export const ground = {
  base: '#141110',
  raised: '#1B1716',
  sunk: '#0F0C0B',
}

                                          
export const ink = (alpha = 1): string => `rgba(242, 236, 227, ${alpha})`

                                                         
export const brass = '#C9A227'

                                                                             
export const sev = {
  ok: '#63C0A0',
  attention: '#DBA53F',
  trouble: '#DF7F73',
}

export const type = {
                                                                              
                                                             
  read: "'Iowan Old Style', 'Palatino Linotype', Palatino, Georgia, serif",
                                                 
  ui: "system-ui, -apple-system, 'Segoe UI', sans-serif",
                                                                               
                                                                 
  machine: "ui-monospace, 'SF Mono', Menlo, Consolas, monospace",
}

                                                                          
                                                                
export const ease = 'cubic-bezier(.22, .61, .36, 1)'

                                                                           
                                                                                 
export const STEP_MS = 420

                                                                             
                                                                            
export const MEASURE = 560

                                                                            
                                                                             
               
export const eyebrow = {
  font: `600 13px ${type.machine}`,
  letterSpacing: '.24em',
  textTransform: 'uppercase' as const,
  color: ink(0.62),
}

                                                                               
                                                                              
                                      
export function button(kind: 'forward' | 'quiet', off = false) {
  const base = {
    font: `600 13px ${type.ui}`,
    letterSpacing: '.06em',
    padding: '13px 26px',
    borderRadius: 2,
    cursor: off ? 'not-allowed' : 'pointer',
    opacity: off ? 0.4 : 1,
    transition: `background 180ms ${ease}, border-color 180ms ${ease}, opacity 180ms ${ease}`,
  }
  if (kind === 'forward') {
    return {
      ...base,
      background: ink(0.93),
      color: ground.base,
      border: `1px solid ${ink(0.93)}`,
    }
  }
  return {
    ...base,
    background: 'transparent',
    color: ink(0.72),
    border: `1px solid ${ink(0.22)}`,
  }
}

export const CLOCK_SLACK = 5

export function steadyAnchor(anchor: number, seconds: number, now: number): number {
  return Math.abs((now - anchor) / 1000 - seconds) > CLOCK_SLACK ? now - seconds * 1000 : anchor
}
