                                                                            
  
                                           
                                                           
  
                                                                             
                               
  
                                                                             
                                                   
  
                                                                              
                                                         
                                                                              
                                                                              
                                                                              
                                                                              
                                                                         
                                                                            
                                                                   
  
                                                                          
                                                                           
                                                                             
  
                                                                              
                                                        
                                                                              
                                                                         
                                                                        
                                                                        
                                                                           
                                                                         
                                 
   
import { useCallback, useEffect, useRef, useState } from 'react'

import { noteVersion, shapeOf, trace } from '../trace.ts'

export type Severity = 'ok' | 'warn' | 'fail'
export type StageState = 'done' | 'current' | 'todo' | 'blocked' | 'degraded'

export interface Check {
  id: string
  label: string
  severity: Severity
                                                  
  value: string
                                                                 
  fix: string
                                                                            
  detail: string
}

export interface Field {
                                                                           
  where?: string
  name: string
  label: string
  control: string
  secret: boolean
  value: string
  state: string
  placeholder: string
  options: string[]
                                                                             
                                                                               
                                                 
  optional: boolean
                                                                             
                                                                               
                                                                              
                     
  shadowed: string[]
                                                                              
                                                                          
  needed?: boolean
}

export interface Action {
  id: string
  label: string
  kind: string
  danger: boolean
  enabled: boolean
  disabled_reason: string
}

export interface Mode {
  id: string
  label: string
  detail: string
  note?: string
  unavailable?: boolean
  /** A caution shown under the choice. */
  warn?: string
}

export interface Stage {
  id: string
  n: number
  label: string
  question: string
  state: StageState
  headline: string
  checks: Check[]
  fields: Field[]
  actions: Action[]
  modes: Mode[]
  mode: string
  blocked_by: string
  resettable: boolean
                                                                              
                                                                            
  rent_blocked?: string
                                                                         
                                                                            
                                  
  frame?: string
}

/** One ComfyUI answering on this computer (server/local_comfy.py discover). */
export interface FoundComfy {
  url: string
  address: string
  version: string
  install: 'desktop' | 'portable' | 'manual'
  python: string
  card: string
  card_type: string
  memory_gb: number
  models: string
  nodes: string
  local: boolean
  chosen: boolean
}

/** What the own-ComfyUI setup screens draw (server/local_comfy.py view). */
export interface LocalView {
  found: FoundComfy[]
  configured: string
  install?: 'desktop' | 'portable' | 'manual'
  card: {
    name: string
    kind: 'nvidia' | 'apple' | 'other' | 'none'
    memory_gb: number
    need_gb: number
    verdict: 'ready' | 'small' | 'apple' | 'none'
    disk_free_gb: number
    disk_need_gb: number
    disk_ok: boolean
  } | null
  approve: {
    files: { name: string, folder: string, bytes: number }[]
    packs: { name: string, folder: string }[]
    packages: { added: string[], kept: string[] } | null
    /** Token settings a file to download needs and that are not set (CIVITAI_TOKEN, HUGGINGFACE_TOKEN). */
    needs?: string[]
    kept: number
    bytes: number
    restart: boolean
    refused: string[]
    ready: boolean
  } | null
  can_fix: string
  error: string
}

export interface Ladder {
  local?: LocalView | null
                                                                         
                                                                     
  jobs?: string[]
  stages: Stage[]
  current: string
  complete: boolean
  config_read_only: boolean
  config_host: string
  writer_tested?: boolean
                                                                        
                                                                           
                                                                            
  version: string
                                                                            
                                                                           
                                                                        
                                                 
  simulating: boolean
}

                                                                             
  
                                                                          
                                                                              
                                                    
   
                                                                                
  
                                                                             
                                                                      
                                                             
   
export interface JobState {
                                                                          
                                                                             
                                             
  budget?: number
  earlier?: boolean
  outdated?: boolean
  kind: string
  state: 'none' | 'running' | 'done' | 'failed'
  running: boolean
  step: string
  steps_done: number
  steps_total: number
  seconds: number
                                                                             
                                                                               
                                                                           
                                       
  detail?: Record<string, number | string>
  error: string
  result: Record<string, unknown>
}

                                                                        
  
                                                                              
                                                                               
                                                                  
   
                                                                            
                                         
export interface ForeignResource {
  id: string
  name: string
  hourly: number
}

export interface PodState {
  stopping?: boolean
  asked: boolean
  pod_id: string
  status: string
  gpu: string
  hourly: number
  address: string
  anomaly: string
  watching: boolean
                                                                          
                                                                        
                                                              
  released?: boolean
  released_pod_id?: string
                                                                       
  released_said?: string
                                                                           
                                                          
  keep_alive?: boolean
                                                         
  idle_release_at?: number | null
  deadline_at?: number | null
                                                                         
                                                                            
                   
                                                                                           
  volume?: { id: string, size_gb: number | null, data_center: string, monthly_usd: number | null } | null
                                                                         
               
  foreign?: ForeignResource[]
}

                                                                       
  
                                                                              
                                                                               
           
   
export interface Preflight {
  completed?: boolean
  rows: Check[]
  ready: boolean
}

export class Refused extends Error {
  said: string
                                                                           
                                                                           
                                                                              
                                               
  detail: unknown

  constructor(said: string, detail?: unknown) {
    super(said)
    this.said = said
    this.detail = detail
  }
}

                                                                            
                                          
export interface ForeignRow {
  kind: string
  id: string
  name: string
  monthly_usd: number
}

export interface ForeignConflict {
  kind: string
  foreign: ForeignRow[]
                                                                                
  acknowledge: string[]
}

                                                                       
  
                                                                        
                                                                        
                                                                         
                                                                             
   
export function foreignDetailOf(error: unknown): ForeignConflict | null {
  if (!(error instanceof Refused)) return null
  const detail = error.detail
  if (detail === null || typeof detail !== 'object') return null
  const { kind, foreign, acknowledge } = detail as Record<string, unknown>
  if (!Array.isArray(foreign) || !Array.isArray(acknowledge)) return null
  const rows: ForeignRow[] = []
  for (const one of foreign) {
    if (one === null || typeof one !== 'object') return null
    const row = one as Record<string, unknown>
    if (typeof row.id !== 'string' || typeof row.name !== 'string') return null
    rows.push({
      kind: typeof row.kind === 'string' ? row.kind : '',
      id: row.id,
      name: row.name,
      monthly_usd: typeof row.monthly_usd === 'number' ? row.monthly_usd : 0,
    })
  }
  if (!acknowledge.every((one) => typeof one === 'string')) return null
  return { kind: typeof kind === 'string' ? kind : '', foreign: rows, acknowledge: acknowledge as string[] }
}

async function call<T>(path: string, body?: unknown): Promise<T> {
                                                               
                                                                        
                                                                               
                                                                        
                                                                              
                                                                             
                                                                               
                                                                
  const method = body === undefined ? 'GET' : 'POST'
  const began = Date.now()
  let answer: Response
  try {
    answer = await fetch(path, {
      method,
      headers: body === undefined ? {} : { 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch (cause) {
                                                                             
                                                                              
                                                                               
                                                                                 
    trace('fetch_failed', { path, method, ms: Date.now() - began,
                            ...shapeOf(cause) })
    throw new Refused('Nothing answered. The library may not be running.')
  }

  const text = await answer.text()
  trace('fetch', { path, method, status: answer.status,
                   ms: Date.now() - began, bytes: text.length })
  let parsed: unknown = null
  try {
    parsed = text === '' ? null : JSON.parse(text)
  } catch {
    trace('fetch_unreadable', { path, method, status: answer.status,
                                body: text.slice(0, 600) })
                                                                                
                                                                          
                                                              
    throw new Refused('That address answered with something this is not able to read.')
  }

  if (!answer.ok) {
    const envelope = (parsed as { error?: { message?: string, detail?: unknown } } | null)?.error
    trace('fetch_refused', { path, method, status: answer.status,
                             said: envelope?.message ?? '' })
    throw new Refused(envelope?.message || 'That did not work.', envelope?.detail)
  }
  return parsed as T
}

                                                               
  
                                                                            
                                                                         
                                                                          
             
   
export function useSetup() {
  const [ladder, setLadder] = useState<Ladder | null>(null)
  const [failing, setFailing] = useState('')
  const alive = useRef(true)

                                                                               
                                                                             
                                                                   
                                                                          
                                                                              
                                                                              
                                                                               
            
  useEffect(() => {
    alive.current = true
    return () => { alive.current = false }
  }, [])

                                                                            
                                                                             
                                                                                      
                                                                              
                                             

                                                                          
                                                                               
                                                                         
                                                                             
                                                                   
  const reload = useCallback(async (): Promise<Ladder | null> => {
    try {
      const next = await call<Ladder>('/api/setup/ladder')
                                                                           
                                                                             
                                                                         
      noteVersion(next.version ?? '')
      if (!alive.current) return null
      setLadder(next)
      setFailing('')
      return next
    } catch (error) {
      if (!alive.current) return null
      setFailing(error instanceof Refused
        ? error.said
        : 'Nothing answered. The library may not be running.')
      return null
    }
  }, [])

  useEffect(() => { void reload() }, [reload])

                                                              
                                                                           
                                                                               
                                                                          
                                                                             
                                                               
                                                                       
                                            
  const job = useCallback(
    (kind: string) => call<JobState>(`/api/setup/job/${kind}`), [])
  const pod = useCallback(() => call<PodState>('/api/setup/pod'), [])
  const forget = useCallback(
    (kind: string) =>
      call<unknown>(`/api/setup/job/${kind}/forget`, {}), [])
  const report = useCallback(
    () => call<{ text: string }>('/api/setup/report'), [])
  const preflight = useCallback(
    (what: string) => call<Preflight>(`/api/setup/check/${what}`), [])
  const stopPod = useCallback(
    () => call<Record<string, unknown>>('/api/setup/pod/stop',
      { confirm: 'stop_pod' }), [])
                                                                           
                                                                            
                                                                             
                                                                          
  const leasePod = useCallback(
    () => call<{ renewed: boolean, idle_release_at: number | null, deadline_at: number | null }>(
      '/api/setup/pod/lease', {}), [])
  const save = useCallback(
    (values: Record<string, string>) =>
      call<unknown>('/api/setup/config', { values }), [])
  const choose = useCallback(
    (stage: string, mode: string) =>
      call<unknown>('/api/setup/mode', { stage, mode }), [])
  const run = useCallback(
    (action: Action, confirm?: string, extra?: Record<string, unknown>) =>
                                                                               
                                                                            
                                                                          
                                                                              
                                              
      endpointFor(action) === 'ladder'
        ? Promise.resolve<Record<string, unknown>>({})
        : call<Record<string, unknown>>(`/api/setup/${endpointFor(action)}`,
            {
                                                                             
                                                                             
                                                                         
                                                                            
                                                                          
                                                          

                                                                           
                                                                              
                                                                            
                                                                       
              kind: action.id,
              ...(confirm === undefined ? {} : { confirm }),
                                                                           
                                                                              
                                                                             
                                                    
              ...(extra ?? {}),
            }), [])

  return {
    ladder,
    failing,
    reload,
    job,
    pod,
    forget,
    report,
    preflight,
    stopPod,
    leasePod,
    save,
    choose,
    run,
  }
}

                                               
  
                                                                              
                                                                              
                                                                         
                                                                           
                                         
   
function endpointFor(action: Action): string {
  if (action.kind === 'probe') {
    return action.id === 'probe_writer' ? 'probe/writer' : 'probe/renderer'
  }
  if (action.kind === 'render') return 'proof-render'
  if (action.kind === 'task') return 'tasks'
  return 'ladder'
}
