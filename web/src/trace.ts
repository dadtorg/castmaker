                                                                                 
  
                                                       
                                                                                
                                           
  
                                                                              
                                                                  
  
                                                                               
                                                                          
                         
  
                                                                                
                                 
                                                                                
                                                                               
                                                                               
                                                                             
                                                      
  
                                                                             
                                                                   
  
                                                                                
                                                            
                                                                                
                                                                           
                                                                          
                                                                         
                    
  
                                                                           
                                                                       
   

                                                                           
                                                                            
type Event = Record<string, unknown> & { kind: string }

const HELD: Event[] = []
                                                                            
                                                                           
                                                
const MOST = 500
const EVERY_MS = 500

let recording = false
let flushing = false
let began = 0

                                                                           
                                                                            
                                                                   
export function trace(kind: string, fields: Record<string, unknown> = {}): void {
  try {
    if (began === 0) began = Date.now()
                                                                             
                                                                          
                                                                            
                                         
                                                                           
                                                                             
                                                                           
                                                              
    HELD.push({
      kind,
      at: new Date().toISOString(),
      t: (Date.now() - began) / 1000,
      ...fields,
    })
    if (HELD.length > MOST) HELD.splice(0, HELD.length - MOST)
  } catch {
                                                                           
                                                                          
                                          
  }
}

                                                        
  
                                                                               
                                                                               
export function shapeOf(error: unknown): Record<string, unknown> {
  if (error instanceof Error) {
    return {
      name: error.name,
      message: error.message,
      stack: (error.stack ?? '').slice(0, 4000),
    }
  }
  return { message: String(error).slice(0, 2000) }
}

async function flush(): Promise<void> {
  if (!recording || flushing || HELD.length === 0) return
  flushing = true
  const sending = HELD.splice(0, HELD.length)
  try {
    await fetch('/api/trace', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ events: sending }),
    })
  } catch {
                                                                          
                                                                           
                                                                          
  }
  flushing = false
}

                                                             
  
                                                                        
                                                                             
                           
export async function startTracing(): Promise<string> {
  let answer: { on?: boolean; path?: string }
  try {
    const said = await fetch('/api/trace')
    if (!said.ok) return ''
    answer = (await said.json()) as { on?: boolean; path?: string }
  } catch {
    return ''
  }
  if (answer.on !== true) {
    HELD.length = 0
    return ''
  }
  recording = true

                                                                             
                                                                          
                                                                             
                                                           
  for (const level of ['error', 'warn'] as const) {
    const original = console[level].bind(console)
    console[level] = (...parts: unknown[]): void => {
      trace(`console.${level}`, {
        text: parts.map((one) =>
          one instanceof Error ? `${one.name}: ${one.message}` : String(one),
        ).join(' ').slice(0, 4000),
      })
      original(...parts)
    }
  }

  window.addEventListener('error', (event) => {
    trace('uncaught', {
      ...shapeOf(event.error ?? event.message),
      source: `${event.filename}:${event.lineno}:${event.colno}`,
    })
  })
  window.addEventListener('unhandledrejection', (event) => {
    trace('unhandled_rejection', shapeOf(event.reason))
  })

                                                                        
                                                                             
                                                                             
                                                              
  window.addEventListener('pagehide', () => {
    if (HELD.length === 0) return
    try {
      const body = JSON.stringify({ events: HELD.splice(0, HELD.length) })
      void fetch('/api/trace', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body,
        keepalive: true,
      })
    } catch {                                                               }
  })

  setInterval(() => { void flush() }, EVERY_MS)
  trace('open', {
    url: location.href,
    agent: navigator.userAgent,
    screen: `${window.innerWidth}x${window.innerHeight}`,
  })
  return answer.path ?? ''
}

                                                                             
                                                                          
                                                                             
                                                                          
                                                                          
                                
let version = ''

export function noteVersion(said: string): void {
  if (said !== '') version = said
}

export function knownVersion(): string {
  return version
}

                                                                           
                                                           
export function tracing(): boolean {
  return recording
}
