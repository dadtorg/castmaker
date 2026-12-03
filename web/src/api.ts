                                                                     
  
                                               
                                                                
                                                                 
                      
                                                                              
        
  
                                                                             
                                                       
  
                                                                              
                             
  
                                                                              
                                    
                                                                              
                                                                              
                                                                            
                                                                          
                                                                               
                                                                         
  
                                                
  
                                                                               
                                                                               
                                                                          
                                                                           
                                                                           
                                                                              
                                               
  
                                                                           
                                                                            
                                                                  
  
                                                                              
                                                             
                                                                              
                                                                              
                                                                             
                                                                               
                                                                          
                                                                           
  
                                                                             
                                                                            
                                                                         
  
                                                                              
                                                
                                                                              
                                                                              
  
                                                        
                                                  
                                                                 
                                                                          
  
                                                                           
                                                                             
                                                                  
   

                                                                             
                                                                           
import { shapeOf, trace } from './trace.ts'

export const UNREACHABLE = 'api.unreachable'
export const UNREADABLE = 'api.unreadable'
export const EMPTY_BODY = 'api.empty_body'
export const REFUSED_SILENTLY = 'api.refused_silently'

                                                                
  
                                                                             
                                                                           
                                                     
   
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly said: string
  readonly localeKey: string
  readonly detail: unknown

  constructor(fields: {
    status: number
    code: string
    said: string
    localeKey: string
    detail: unknown
  }) {
                                                                          
                                                                          
                                              
    super(`${fields.localeKey} (status ${fields.status})`)
    this.name = 'ApiError'
    this.status = fields.status
    this.code = fields.code
    this.said = fields.said
    this.localeKey = fields.localeKey
    this.detail = fields.detail
  }
}

type Envelope = { error?: { code?: unknown; message?: unknown; detail?: unknown } }

                                                                    
  
                                                                          
                                                                              
                                                                           
                                                                          
   
function refusalFrom(body: unknown, status: number): ApiError {
  const error = (body as Envelope | null)?.error
  if (error && typeof error.message === 'string' && error.message !== '') {
    return new ApiError({
      status,
      code: typeof error.code === 'string' ? error.code : '',
      said: error.message,
      localeKey: REFUSED_SILENTLY,
      detail: error.detail,
    })
  }
  return new ApiError({
    status,
    code: '',
    said: '',
    localeKey: REFUSED_SILENTLY,
    detail: body,
  })
}

                                                                              
  
                                                                          
                                                                             
                                                      
   
async function read(response: Response): Promise<unknown> {
  if (response.status === 204) return null
  const text = await response.text()
  if (text === '') {
    throw new ApiError({
      status: response.status,
      code: '',
      said: '',
      localeKey: EMPTY_BODY,
      detail: null,
    })
  }
  try {
    return JSON.parse(text) as unknown
  } catch {
    throw new ApiError({
      status: response.status,
      code: '',
      said: '',
      localeKey: UNREADABLE,
      detail: text.slice(0, 400),
    })
  }
}

async function send(
  method: string,
  path: string,
  body?: unknown,
): Promise<unknown> {
  let response: Response
  const began = Date.now()
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch (cause) {
    trace('api_failed', { path, method, ms: Date.now() - began,
                          ...shapeOf(cause) })
                                                                             
                                                                               
                                                                              
                                                                         
                              
    throw new ApiError({
      status: 0,
      code: '',
      said: '',
      localeKey: UNREACHABLE,
      detail: { path, cause },
    })
  }

                                                                            
                                                                            
                                                       
  trace('api', { path, method, status: response.status,
                 ms: Date.now() - began })
  const payload = await read(response)
  if (!response.ok) throw refusalFrom(payload, response.status)
  return payload
}

export const api = {
  get: <T>(path: string): Promise<T> => send('GET', path) as Promise<T>,
  post: <T>(path: string, body?: unknown): Promise<T> =>
    send('POST', path, body ?? {}) as Promise<T>,
}
