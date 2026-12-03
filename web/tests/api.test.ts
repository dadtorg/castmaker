                                                                            
  
               
  
                                                                          
                                                                            
                                                                           
                                                                   
  
                                                                          
                                                                             
                                                     
   
import { test, afterEach } from 'node:test'
import assert from 'node:assert/strict'

import {
  ApiError,
  EMPTY_BODY,
  REFUSED_SILENTLY,
  UNREACHABLE,
  UNREADABLE,
  api,
} from '../src/api.ts'

const realFetch = globalThis.fetch

afterEach(() => {
  globalThis.fetch = realFetch
})

                                                  
  
                                                                         
                                                                             
                                                                         
                                                 
   
function serve(body: string, status = 200): void {
  const payload = status === 204 ? null : body
  globalThis.fetch = (async () =>
    new Response(payload, { status })) as typeof globalThis.fetch
}

                                                     
function refuseConnection(): void {
  globalThis.fetch = (async () => {
    throw new TypeError('fetch failed')
  }) as typeof globalThis.fetch
}

async function failure(run: () => Promise<unknown>): Promise<ApiError> {
  try {
    await run()
  } catch (error) {
    assert.ok(error instanceof ApiError, `expected ApiError, got ${String(error)}`)
    return error
  }
  throw new Error('expected the call to fail, and it resolved')
}

                                                                               

test('a 200 returns the parsed body', async () => {
  serve('{"stages":[],"current":"","complete":false}')
  const body = await api.get<{ current: string }>('/api/setup/ladder')
  assert.equal(body.current, '')
})

                                                                               

test('the server\'s own sentence survives, because it holds the remedy', async () => {
  serve(
    JSON.stringify({
      error: {
        code: 'invalid',
        message: 'COMFY_URL is not a URL. Set it in .env.',
        detail: { key: 'COMFY_URL' },
      },
    }),
    422,
  )
  const error = await failure(() => api.post('/api/setup/config', {}))
  assert.equal(error.said, 'COMFY_URL is not a URL. Set it in .env.')
  assert.equal(error.code, 'invalid')
  assert.equal(error.status, 422)
  assert.deepEqual(error.detail, { key: 'COMFY_URL' })
})

test('a refusal with no message points at a key rather than reading blank', async () => {
                                                                              
                                                                           
                                                     
  serve('<html>Internal Server Error</html>', 500)
  const error = await failure(() => api.get('/api/setup/ladder'))
  assert.equal(error.said, '')
  assert.equal(error.localeKey, UNREADABLE)
})

test('a JSON refusal with an empty message still points at a key', async () => {
  serve(JSON.stringify({ error: { code: 'invalid', message: '' } }), 422)
  const error = await failure(() => api.get('/api/setup/ladder'))
  assert.equal(error.said, '')
  assert.equal(error.localeKey, REFUSED_SILENTLY)
})

                                                                                

test('a body that is not JSON throws instead of resolving empty', async () => {
                                                                            
                                                      
  serve('not json at all', 200)
  const error = await failure(() => api.get('/api/setup/tasks'))
  assert.equal(error.localeKey, UNREADABLE)
  assert.equal(error.status, 200, 'the status it arrived with is kept')
})

test('a 200 with an empty body is a fault, and a 204 is not', async () => {
  serve('', 200)
  const error = await failure(() => api.get('/api/setup/tasks'))
  assert.equal(error.localeKey, EMPTY_BODY)

  serve('', 204)
  assert.equal(await api.post('/api/setup/mode', { stage: 'renderer' }), null)
})

test('an unreachable server is named as such, with the path in the detail', async () => {
  refuseConnection()
  const error = await failure(() => api.get('/api/setup/ladder'))
  assert.equal(error.localeKey, UNREACHABLE)
  assert.equal(error.status, 0)
  assert.equal((error.detail as { path: string }).path, '/api/setup/ladder')
})

                                                                             

test('no failure carries a translatable sentence this application wrote', () => {
                                                                              
                                                                              
                                                                            
                                                                       
  const error = new ApiError({
    status: 0,
    code: '',
    said: '',
    localeKey: UNREACHABLE,
    detail: null,
  })
  assert.equal(error.message.includes(UNREACHABLE), true)
  assert.equal(/[a-z] [a-z]+ [a-z]+ [a-z]+ [a-z]/.test(error.message), false,
    'Error.message reads as prose, which means a screen could print it')
})

                                                                                

test('a failed request is attempted exactly once', async () => {
                                                                            
                                                                                           
                                          
  let calls = 0
  globalThis.fetch = (async () => {
    calls += 1
    throw new TypeError('fetch failed')
  }) as typeof globalThis.fetch
  await failure(() => api.get('/api/setup/ladder'))
  assert.equal(calls, 1)
})
