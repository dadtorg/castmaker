                                                                                     
  
                  
  
                                                                               
                                                                           
  
                                                                              
                                                                              
                    
  
                                                                              
                                           
                                                                              
                                                                           
                                                                              
                                                                              
                                                                               
                                            
  
                                                                             
                                                                            
                                                                      
  
                                                                           
                                                                           
                                                             
  
                                                                              
                                                        
                                                                              
                                                                              
                                                                            
                                                                               
                                                       
  
                                                                                
                                                                                
                                                       
   
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { shapeOf, trace } from '../trace.ts'
import { MACHINE_CHANGED } from '../MachinePill.tsx'
import { Frame } from './Frame.tsx'
import { LastAttempt, Choice, Entry, ForeignConfirm, Installing, RehearsalBanner, Rows, Status, Ticker, Trouble, Waiting } from './parts.tsx'
import { MEASURE, button, ease, eyebrow, ground, ink, type } from './look.ts'
import { everyStageDone, isSettled, studioOffered } from './earned.ts'
import { cardsFor, markFor } from './cards.ts'
import type { Card } from './cards.ts'
import { checkRow, connectionLines } from './connections.ts'
import type { Line } from './connections.ts'
import { useSetup } from './wire.ts'
import { Refused, foreignDetailOf } from './wire.ts'
import type { ForeignRow } from './wire.ts'
import { LocalApprove, LocalCard, LocalFound, LocalWorking } from './LocalComfy.tsx'
import { StudioHandoff, LocalPreparation, freshStudioStart, useOpenStudio } from './StudioHandoff.tsx'
import type { ReactNode } from 'react'
import type { Action, Check, JobState, Ladder, PodState, Preflight, Stage } from './wire.ts'

                                                          
  
                                                                               
                                                                           
                                                                            
                                                                               
                                                                      
   
const WALK = ['machine', 'renderer', 'stocked', 'first'] as const

                                                                   
  
                                                                            
                                                                            
                                                                             
   
function podWorthShowing(seen: PodState): boolean {
  return seen.pod_id !== '' || seen.anomaly !== '' || seen.stopping === true
    || seen.keep_alive === true || seen.released === true
    || seen.volume != null
    || (seen.foreign !== undefined && seen.foreign.length > 0)
}

                                                                   
  
                                                                             
                                                                             
                                                                        
                                                
   
const settled = isSettled

export function Onboard({ onStudio, entry, cameFrom }: { onStudio?: () => void, entry?: 'writer', cameFrom?: 'studio' | 'renderer' | null }) {
  const { ladder, failing, reload, save, choose, run, job, pod,
    preflight, forget, report } = useSetup()
                                                      
                                                                             
                                                                              
                                                                          
                                                                             
                                                              
  const [at, setAt] = useState(0)
                                                                         
                                                                            
                                                                            
                                                                             
                                                                
  const [started, setStarted] = useState(entry === 'writer' || (cameFrom ?? null) !== null)
  const [wentToRenderer, setWentToRenderer] = useState(false)
  const [reviewing, setReviewing] = useState(cameFrom === 'studio')
  const [enteredWriter, setEnteredWriter] = useState(false)
                                                                              
                                                                          
                                                                        
                              
  const [foreignPrompt, setForeignPrompt] = useState<{
    action: Action
    rows: ForeignRow[]
    acknowledge: string[]
  } | null>(null)
  const [busy, setBusy] = useState('')
  const [says, setSays] = useState('')
  const [said, setSaid] = useState('')
  const [frame, setFrame] = useState('')
  const [working, setWorking] = useState<JobState | null>(null)
                                                                              
                                                                           
                                                                               
                                                                    

                                                                          
                                                                              
                                                                          
                                                                           
                                                

                                                                           
                                                                             
                                                                         
                                                                             
                                                                         
  const [ended, setEnded] = useState<JobState[]>([])
  const [lastAttempt, setLastAttempt] = useState<JobState | null>(null)
  const wasRunning = useRef<Record<string, boolean>>({})
  const [machine, setMachine] = useState<PodState | null>(null)
                                                                            
                                                                             
                                                      
  const moving = false
                                                                        
                                                                           
                                                                              
                                                                              
                                                                              
                                                                            
                                                              
                                                                    
  const [poke, setPoke] = useState(0)
  const [ahead, setAhead] = useState<Preflight | null>(null)
  const [asking, setAsking] = useState(false)
                                                          
                                                                               
                                                                       
                                                                           
                                                                             
                                         
                                                                           
                                                                             
                                                                         
                                                                          
                                                                             
                                                                       
  const [worldMoved, setWorldMoved] = useState(0)
                                                          
                                                                            
                                                                            
                                                                             

                                                            
                                                                               
                                                                             
                                                                             
                                                                               
                                                            
  const CHECK_FOR: Record<string, string> = {
    'renderer.runpod': 'runpod',
    'renderer.civitai': 'downloads',
    'renderer.disk': 'disk',
    'renderer.machine': 'machine',
    'renderer.setup': 'setup',
  }
  const askAhead = useCallback(async (what: string): Promise<void> => {
    setAsking(true)
    try {
      setAhead(await preflight(what))
    } catch (cause) {
                                                                            
                                                                               
                                                                  
      trace('preflight_failed', { what, ...shapeOf(cause) })
    }
    setAsking(false)
  }, [preflight])

                                                             
                                                                            
                                                                          
                                                                            
                                                                               
                                                                          
                         
  useEffect(() => {
    let alive = true
    let timer: ReturnType<typeof setTimeout> | undefined
    const ask = async (): Promise<void> => {
      try {
        const seen = await pod()
        if (!alive) return
                                                                              
                                                                      
                                                                          
                                                                        
                                                                              
                                                                             
                                                                              
        if (!seen.asked) {
          trace('pod_unasked', { trouble: seen.anomaly })
          setMachine(held => held ? { ...held, anomaly: seen.anomaly } : seen)
        } else {
          setMachine(podWorthShowing(seen) ? seen : null)
        }
      } catch (cause) {
                                                                           
                                                                              
                                                                    
        trace('pod_poll_failed', shapeOf(cause))
      }
      if (alive) timer = setTimeout(() => void ask(), 6000)
    }
    void ask()
    return () => { alive = false; if (timer !== undefined) clearTimeout(timer) }
  }, [pod])

                                                                               
                                                                        
                                                                              
                                                                           

                                          
                                                                               
                                                                             
                                                                           
                                                                           
                                                                             
                                                                             
                          
                                                                           
                                                                           
                                                               
  const kindList = (ladder?.jobs ?? []).join(',')
  const kinds = useMemo(
    () => (kindList === '' ? [] : kindList.split(',')), [kindList])
  useEffect(() => {
    let alive = true
    let timer: ReturnType<typeof setTimeout> | undefined
                                                                            
                                                                         
                                                    

                                                                              
                                                                              
                                                                               
                                                                          
                                                                               
                                                                               
                             

                                                                             
                                                                               
                                                                                
    const ask = async (): Promise<void> => {
      const answered: JobState[] = []
      for (const kind of kinds) {
        try {
          const seen = await job(kind)
          if (!alive) return
          if (seen.state !== 'none') answered.push(seen)
        } catch (cause) {
                                                                            
                                                                           
                                                                          
          trace('job_poll_failed', { kind, ...shapeOf(cause) })
        }
      }
      if (!alive) return
                                                                              
                                                                           
                                                                              
                                          
      setLastAttempt(answered.find((one) => one.state === 'failed' && one.earlier === true && one.outdated !== true) ?? null)
      const showing = answered.find((one) => one.running)
        ?? answered.find((one) => one.state === 'failed' && one.earlier !== true)
        ?? answered[0]
      if (showing === undefined) { setWorking(null); return }
                                                                        
                                                                     
                                                                       
                                                                      
                                                              
      setStarted(true)
                                                                              
                                                              

                                                                          
                                                                         
                                                                     
                                                                            
                                                                        
                                    

                                                                          
                                                                      
                                                                              
                                                                             
                                                                             

                                                                       
                                                                             
                                                                
      const finished: JobState[] = []
      let anyEnded = false
      for (const one of answered) {
        const before = wasRunning.current[one.kind] === true
        wasRunning.current[one.kind] = one.running
        if (!before || one.running) continue
        anyEnded = true
                                                                           
                            
        if (one.state === 'done') finished.push(one)
      }
      if (anyEnded) void reload()
                                                                             
                                    

                                                                         
                                                                            
                                                                             
                                                                           
                                                                         
                                                

                                                                               
                                                                            
                                                                                
                                       
      if (finished.length > 0) {
        setEnded((waiting) => [...waiting, ...finished.filter(
          (one) => !waiting.some((held) => held.kind === one.kind))])
      }
      setWorking(showing)
      if (showing.running) timer = setTimeout(() => void ask(), 1500)
    }
    void ask()
    return () => { alive = false; if (timer !== undefined) clearTimeout(timer) }
  }, [job, reload, kinds, poke])

  const stages = useMemo(() => {
    const byId = new Map((ladder?.stages ?? []).map((one) => [one.id, one]))
    return WALK.map((id) => byId.get(id)).filter((one): one is Stage => one !== undefined)
  }, [ladder])

                                                            

                                                                         
                                                                              
                                                                             
                                                                               
                                                                              

                                                                             
                                                                              
                                                   
     

                                                                           
                                                                          
                                                                             
                                                                             
                                                          
  const act = useCallback(async (id: string, says: string,
                                 work: () => Promise<unknown>): Promise<boolean> => {
    setBusy(id)
    setSays(says)
    setSaid('')
    let kept = true
    try {
      await work()
                                                                          
                                                                            
                                       
      await reload()
    } catch (error) {
                                                                           
                                                                             
                                                                             
                                                                     
      setSaid(error instanceof Refused ? error.said : 'That did not work.')
      kept = false
    } finally {
      setBusy('')
    }
    return kept
  }, [reload])

                                           
    
                                                                              
                                                                               
                                                                           
                                                                            
                                                                    
    
                                                                            
                                                                 
     
  const perform = useCallback(async (action: Action, extra?: Record<string, unknown>) => {
    try {
      const answer = await run(action, action.danger ? action.id : undefined, extra)
                                                                              
                                                                             
                     
      if (answer?.['started'] === true) setPoke((was) => was + 1)
      const path = answer?.['media_path']
      if (typeof path === 'string' && path !== '') setFrame(path)
      if (action.id === 'probe_writer' && answer?.['ok'] === false) {
        await reload()
        throw new Refused(typeof answer['error'] === 'string' && answer['error'] !== ''
          ? answer['error']
          : 'The writer did not pass its test.')
      }
      if (action.kind === 'render'
          && answer?.['ok'] === false
          && typeof answer['error'] === 'string') {
                                                                             
                                                                           
                                                                               
                                                                               
                                                                                
        setFrame('')
        throw new Refused(answer['error'])
      }
    } catch (error) {
                                                                               
                                                                              
                                                                      
                                                                        
                                                                             
                                                                        
                                     
      const detail = foreignDetailOf(error)
      if (detail !== null && action.kind === 'task') {
        setForeignPrompt({ action, rows: detail.foreign, acknowledge: detail.acknowledge })
        return
      }
      throw error
    }
  }, [run, reload])

                                                                            
                                                                        
                                                                        
  const cardNow = ladder === null
    ? ''
    : (cardsFor(ladder)[Math.max(0, Math.min(at, cardsFor(ladder).length - 1))]?.id ?? '')
  useEffect(() => {
                                                                              
                                                                             
                                                                             
                                                                            
                                                                
    setAhead(null)
                                                                            
                                                                           
    setForeignPrompt(null)
    const what = CHECK_FOR[cardNow]
    if (what === undefined) return
    void askAhead(what)
                                                                             
                                                                             
                         
  }, [cardNow, askAhead, worldMoved])

                                                                          
                                                                            
                                                                            
                                                                            
  useEffect(() => {
    const look = (): void => setPoke((was) => was + 1)
    window.addEventListener(MACHINE_CHANGED, look)
    return () => window.removeEventListener(MACHINE_CHANGED, look)
  }, [])
  useEffect(() => {
    if (cameFrom !== 'renderer' || wentToRenderer || ladder === null) return
    const idx = cardsFor(ladder).findIndex((one) => one.action?.id === 'set_up_renderer')
    if (idx >= 0) setAt(idx)
    setWentToRenderer(true)
  }, [cameFrom, wentToRenderer, ladder])
  useEffect(() => {
    if (entry !== 'writer' || enteredWriter || ladder === null) return
    const idx = cardsFor(ladder).findIndex((one) => one.stage === 'writer')
    if (idx >= 0) setAt(idx)
    setEnteredWriter(true)
  }, [entry, enteredWriter, ladder])



  const version = ladder?.version ?? ''

                                                                            
                                                                             
  const banner = ladder !== null && ladder.simulating ? <RehearsalBanner /> : null
  const note = lastAttempt === null ? null : (
    <LastAttempt
      said={lastAttempt.error}
      fetchReport={report}
      onDismiss={() => {
        const kind = lastAttempt.kind
        setLastAttempt(null)
        void forget(kind).catch((cause: unknown) => {
          trace('forget_failed', { kind, ...shapeOf(cause) })
        })
      }}
    />
  )

                                       
                                                                           
                                                                           
                                                                               
                                                                           
                                                 
                                                                           
                                                                               
                                                                             
                                                                             
                                                                            
                                                                         
               
                                                                             
                                                                              
                                                                            
                                             
                                                                           
                                                                            
                                                      
  const showingEnded = ended[0]
  if (showingEnded !== undefined && showingEnded.kind === 'adopt') {
    return (
      <>{banner}
        <LocalWorking job={showingEnded} version={version} step={4} of={6} fetchReport={report}
          onDismiss={() => {
            const kind = showingEnded.kind
            setEnded((waiting) => waiting.filter((one) => one.kind !== kind))
            setWorking(null)
            if (showingEnded.state === 'done') {
              const list = ladder === null ? [] : cardsFor(ladder)
              const first = list.findIndex((one) => one.stage === 'first')
              if (first >= 0) setAt(first)
            }
            setWorldMoved((n) => n + 1)
            void reload()
            void forget(kind).catch((cause: unknown) => {
              trace('forget_failed', { kind, ...shapeOf(cause) })
            })
          }} />
      </>
    )
  }
  if (showingEnded !== undefined) {
    return (
      <>{banner}
        <Working
          job={showingEnded}
          version={version}
          more={ended.length - 1}
          fetchReport={report}
          onDismiss={() => {
            const kind = showingEnded.kind
            setEnded((waiting) => waiting.filter((one) => one.kind !== kind))
            setWorking(null)
                                                                                               
                                                                                                                                                     
            if (showingEnded.state === 'done' && ended.length === 1) {
                                                                                         
                                                              
              const list = ladder === null ? [] : cardsFor(ladder)
              const first = list.findIndex((one) => one.stage === 'first')
              setAt((was) => (showingEnded.kind === 'provision' && first >= 0 ? first : was + 1))
            }
                                                                         
                                                                           
                                                                            
                                                                       
                                                                             
                                                                           
                                                                             
                                                         
            setWorldMoved((n) => n + 1)
            void reload()
            void forget(kind).catch((cause: unknown) => {
              trace('forget_failed', { kind, ...shapeOf(cause) })
            })
          }}
        />
      </>
    )
  }
  if (working !== null && working.kind === 'adopt' && (working.running || (working.state === 'failed' && working.earlier !== true))) {
    return (
      <>{banner}
        <LocalWorking job={working} version={version} step={4} of={6} fetchReport={report}
          onDismiss={working.running ? undefined : () => {
            setWorking(null)
            setWorldMoved((n) => n + 1)
            void reload()
            void forget(working.kind).catch((cause: unknown) => {
              trace('forget_failed', { kind: working.kind, ...shapeOf(cause) })
            })
          }} />
      </>
    )
  }
  if (working !== null && (working.running || (working.state === 'failed' && working.earlier !== true))) {
    return (
      <>{banner}
        <Working
          job={working}
          version={version}
          fetchReport={report}
          onStudio={working.running && ladder !== null && isSettled(ladder.stages.find((one) => one.id === 'first')) ? onStudio : undefined}
          onDismiss={working.running ? undefined : () => {
            setWorking(null)
            setWorldMoved((n) => n + 1)
            void reload()
            void forget(working.kind).catch((cause: unknown) => {
                                                                            
                                                                             
                                                                           
                                                    
              trace('forget_failed', { kind: working.kind, ...shapeOf(cause) })
            })
          }}
        />
      </>
    )
  }

  if (!started) return <>{banner}<Welcome onBegin={() => setStarted(true)} loading={ladder === null} version={version} /></>

                                                                     
                                                                                
                                                                               
                                                                             
                                                                               
                                                                          
                                                                              
                                                                               
                                                                           
                                                                         
  if (failing !== '' && ladder === null) {
    return <>{banner}<Unreachable said={failing} onRetry={() => { void reload() }} version={version} /></>
  }
  if (ladder === null) return <>{banner}<Reading version={version} /></>
  if (stages.length === 0) {
    return <>{banner}<Unreachable said="This build has no steps to show." onRetry={() => { void reload() }} version={version} /></>
  }

  const cards = cardsFor(ladder)
                                                                            
                                                                          
                                                                        
                                                                             
                                                                           
  const card = cards[Math.max(0, Math.min(at, cards.length - 1))] as Card
  const stage = (ladder.stages.find((one) => one.id === card.stage)
    ?? stages[0]) as Stage
  const done = card.stage === 'writer' ? ladder.writer_tested === true : settled(stage)
  const mark = markFor(cards, Math.max(0, Math.min(at, cards.length - 1)))
                                                                             
                                                                             
                                                                           
                                                  
  const writerStart = cards.findIndex((one) => one.stage === 'writer')
  const firstIndex = cards.findIndex((one) => one.stage === 'first')
  const handoff = studioOffered(ladder.stages, entry)
  const writerLast = studioOffered(ladder.stages)

  if (reviewing && everyStageDone(ladder)) {
    const lines = connectionLines(ladder, cards, machine, {
      preflight: async (what) => (await preflight(what)).rows,
      probe: async (action) => {
        const answer = await run(action)
        void reload()
        return answer
      },
    })
    return <>{banner}<Connections
      lines={lines}
      version={version}
      onStudio={onStudio}
      onChange={(index) => { setSaid(''); setReviewing(false); setAt(index) }}
    /></>
  }

  if (card.id === 'renderer.prepare') {
    return <>{banner}<LocalPreparation onNext={() => setAt(was => was + 1)} onBack={() => setAt(was => Math.max(0, was - 1))} />{handoff && <StudioHandoff onStudio={onStudio} />}</>
  }

                                                                         
                                                                              
                                                                         
                                                                          
                                                                          
                                                   
  const local = ladder.local ?? null
  if (local !== null && stage.mode === 'local' && card.id === 'renderer.address') {
    return <>{banner}<LocalFound
      local={local}
      field={card.fields.find((one) => one.name === 'COMFY_URL')}
      probe={card.action}
      warn={card.checks.find((one) => one.id === 'renderer.exposure')?.value ?? ''}
      step={1} of={6} version={version}
      busy={busy !== ''} said={said}
      onSave={(values, then) => act('save', 'Testing', async () => {
        await save(values)
        if (then !== undefined) await perform(then)
      })}
      onReload={() => { void reload() }}
      onNext={() => { setSaid(''); setAt((was) => Math.min(was + 1, cards.length - 1)) }}
      onBack={() => { setSaid(''); setAt((was) => Math.max(0, was - 1)) }}
    /></>
  }
  if (local !== null && card.id === 'local.card') {
    return <>{banner}<LocalCard
      local={local} step={2} of={6} version={version}
      onNext={() => setAt((was) => Math.min(was + 1, cards.length - 1))}
      onBack={() => setAt((was) => Math.max(0, was - 1))}
      onRent={() => {
        const choose_at = cards.findIndex((one) => one.id === 'renderer.choose')
        void act('mode', 'Setting that up', () => choose('renderer', 'rented'))
          .then((kept) => { if (kept && choose_at >= 0) setAt(choose_at) })
      }}
    /></>
  }
  if (local !== null && card.id === 'stocked' && cards.some((one) => one.id === 'local.card')) {
    return <>{banner}<LocalApprove
      local={local} fields={card.fields} action={card.action}
      step={3} of={6} version={version} busy={busy !== ''} said={said}
      onSave={(values) => act('save', 'Saving', () => save(values))}
      onRun={(action) => void act(action.id, waitingWord(action), () => perform(action))}
      onNext={() => { setSaid(''); setAt((was) => Math.min(was + 1, cards.length - 1)) }}
      onBack={() => { setSaid(''); setAt((was) => Math.max(0, was - 1)) }}
    /></>
  }
  if (card.stage === 'first' && done) {
    return (
      <>{banner}
        <Finished
          ladder={ladder}
          frame={frame}
          onWriter={() => { if (writerStart >= 0) setAt(writerStart) }}
          onStudio={onStudio}
          disk={machine?.volume?.id ?? ''}
          version={version}
        />
      </>
    )
  }

  return (
    <>
    {banner}
    {handoff && <StudioHandoff onStudio={onStudio} />}
    <Step
      notice={note}
      stage={stage}
      step={mark.step}
      of={mark.of}
      done={done}
      busy={busy}
      moving={moving}
      says={says}
      said={said !== '' ? said : failing}
      frame={frame}
      writerTested={ladder.writer_tested === true}
      writerLast={writerLast}
      readOnly={ladder.config_read_only}
      version={version}
      card={card}
      ahead={CHECK_FOR[card.id] !== undefined ? ahead : null}
      asking={asking}
      fetchReport={report}
      onRecheck={() => {
        const what = CHECK_FOR[card.id]
        if (what !== undefined) void askAhead(what)
      }}
                                                                             
                                                                            
                                                                         
                                                                    
                                                                          
                                                                       
                                                                              
      onNext={() => { setSaid(''); setAt((was) => (
        card.id === 'writer.key' && writerLast && firstIndex >= 0 ? firstIndex : Math.min(was + 1, cards.length - 1)
      )) }}
      onBack={() => {
        setSaid('')
        if (at === 0) { setStarted(false); return }
        setAt((was) => was - 1)
      }}
      onChoose={(mode) => {
                                                                            
                                                                          
                                                               
        void act('mode', 'Setting that up', () => choose(stage.id, mode))
      }}
                                                                          
                                                                          
                                                                          
                                                          
      onSave={(values, then) => act(
        'save',
        then === undefined ? 'Saving' : waitingWord(then),
        async () => {
          await save(values)
          if (then === undefined) return
                                                                             
                                                                           
                                                                          
                                                                              
                                                                           
                                                                             
                                                                             
          if (then.kind === 'reload') {
            const what = CHECK_FOR[card.id]
            if (what !== undefined) await askAhead(what)
            return
          }
          await perform(then)
        },
      )}
      onRun={(action) => void act(action.id, waitingWord(action), () => perform(action))}
                                                                            
                                                                            
                                                                              
      foreignConfirm={foreignPrompt === null || foreignPrompt.action.id !== card.action?.id ? null : {
        rows: foreignPrompt.rows,
        busy: busy !== '',
        onCancel: () => setForeignPrompt(null),
        onConfirm: () => {
          const prompt = foreignPrompt
          void act(prompt.action.id, waitingWord(prompt.action),
            () => perform(prompt.action, { acknowledge_foreign: prompt.acknowledge }))
            .then(() => setForeignPrompt(null))
        },
      }}
    />
    </>
  )
}

                                                 
  
                                                                             
                                                                        
                                                                            
                                                                               
                                                 
   
function waitingWord(action: Action): string {
  if (action.kind === 'render') return 'Rendering the first frame -- this can take a minute or two'
  if (action.kind === 'probe') return 'Testing the connection'
  return action.label
}

                                                                             
function Working({ job, version, onDismiss, onStudio, fetchReport, more = 0 }: {
  onStudio?: () => void
  job: JobState
  version: string
                                                                             
                                                                      
  more?: number
  onDismiss?: () => void
                                                              
  fetchReport: () => Promise<{ text: string }>
}) {
  const failed = job.state === 'failed'
  const finished = job.state === 'done'
                                                                            
                                                                              
                                                                            
                                                                            
                                       
  const [seen, setSeen] = useState<string[]>([])
  useEffect(() => {
    const said = job.step
    if (said === '') return
    setSeen((was) => (was[was.length - 1] === said ? was : [...was.slice(-8), said]))
  }, [job.step])
  return (
    <Frame
      step={2}
      of={4}
      eyebrow={onStudio !== undefined ? 'STARTING THE MACHINE' : job.kind === 'provision' ? 'SETTING UP THE RENDERER' : 'GETTING THE FILES'}
      question={failed ? 'That did not finish.'
        : finished ? 'That is done.'
        : onStudio !== undefined ? 'Starting the machine.'
        : 'Setting it up.'}
      version={version}
      footer={onDismiss === undefined ? (onStudio === undefined ? undefined : (
        <button type="button" style={button('forward')} onClick={onStudio}>BACK TO STUDIO</button>
      )) : (
        <button type="button" style={button('forward')} onClick={onDismiss}>
          {finished
            ? (more > 0 ? `NEXT (${more} MORE)` : 'CARRY ON')
            : 'BACK TO SETUP'}
        </button>
      )}
    >
      {!failed && !finished && <Ticker seconds={job.seconds} />}
      {finished ? (
        <Done job={job} />
      ) : failed ? (
        <Trouble said={job.error} fetchReport={fetchReport} />
      ) : (
        <Installing
          step={job.step}
          done={job.steps_done}
          total={job.steps_total}
          seconds={job.seconds}
          budget={job.budget}
          detail={job.detail}
          history={seen}
          note={job.kind === 'provision'
            ? 'You can leave this page. The work keeps going.'
            : 'Stopping keeps what has already arrived.'}
        />
      )}
    </Frame>
  )
}

                                                
  
                                                                            
                                                                             
                                                                              
                                                                             
                  
  
                                                                             
                                                                    
                                                                             
   
                                                                                                  
const RESULT_LABELS: Record<string, string> = {
  COMFY_URL: 'Renderer address',
  volume_id: 'Disk',
}

function Done({ job }: { job: JobState }) {
  const said = String(job.result['said'] ?? '')
  const minutes = Math.floor(job.seconds / 60)
  const seconds = Math.round(job.seconds % 60)
  const took = minutes === 0
    ? `${seconds} seconds`
    : `${minutes} minute${minutes === 1 ? '' : 's'} ${seconds} seconds`
                                                                             
                                                                   
  const rows = Object.entries(job.result)
    .filter(([name, value]) =>
      name !== 'said' && typeof value !== 'object' && String(value) !== '')
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
      <div style={{ font: `15px/1.6 ${type.ui}`, color: ink(0.72) }}>
        {job.steps_total} of {job.steps_total} steps, in {took}.
      </div>
      {said === '' ? null : (
        <div style={{ font: `15px/1.6 ${type.ui}`, color: ink(0.72) }}>{said}</div>
      )}
      {rows.length === 0 ? null : (
        <dl style={{
          display: 'grid',
          gridTemplateColumns: 'auto 1fr',
          gap: '7px 20px',
          margin: 0,
          font: `13px/1.5 ${type.machine}`,
          color: ink(0.55),
        }}>
          {rows.map(([name, value]) => (
            <Fragment key={name}>
              <dt style={{ color: ink(0.38) }}>{RESULT_LABELS[name] ?? name}</dt>
              <dd style={{ margin: 0, color: ink(0.72), wordBreak: 'break-all' }}>
                {String(value)}
              </dd>
            </Fragment>
          ))}
        </dl>
      )}
    </div>
  )
}

                                                                                

                                                                         
                                                                      
                                                                            
                                                                           
                                                                  
                                                                          
export function Step({ notice, stage, step, of, done, busy, moving, says, said, frame, writerTested = false, writerLast = false, readOnly, version, card, ahead, asking, fetchReport, onRecheck, onNext, onBack, onChoose, onSave, onRun, foreignConfirm }: {
  notice?: ReactNode
  stage: Stage
  step: number
  of: number
  done: boolean
  busy: string
  moving: boolean
  says: string
  said: string
  frame: string
  readOnly: boolean
  version: string
                                                                 
  card: Card
                                                                           
                                                       
  ahead: Preflight | null
  asking: boolean
  fetchReport: () => Promise<{ text: string }>
  onRecheck: () => void
  writerTested?: boolean
  writerLast?: boolean
  onNext: () => void
  onBack?: () => void
  onChoose: (mode: string) => void
  onSave: (values: Record<string, string>, then?: Action) => Promise<boolean>
  onRun: (action: Action) => void
                                                                             
                                                                          
  foreignConfirm?: {
    rows: { kind: string, id: string, name: string, monthly_usd: number }[]
    busy: boolean
    onConfirm: () => void
    onCancel: () => void
  } | null
}) {
                                                                           
                                                                        
                 
  const [draft, setDraft] = useState<Record<string, string>>({})
                                                                           
                                                                               
                                                     
  const [acted, setActed] = useState(false)
  useEffect(() => { setDraft({}); setActed(false) }, [card.id, stage.mode])

                                          
                                                                             
                                                                         
                                                                           
                                                                        
                                                                            
                                                                           
                                      

                                                                             
                                                                            
  const choose = (mode: string) => { onChoose(mode) }
                                                                           
                                                                             
                                                                            
                                                                         
                                                                            
                                                                              
                                                     

                                                                            
                                                                    
  const saveNow = (values: Record<string, string>, then?: Action) => {
    setActed(true)
    void onSave(values, then).then((kept) => { if (kept) setDraft({}) })
  }
  const runNow = (action: Action) => {
    setActed(true)
    if (action.kind === 'reload') { onRecheck(); return }
    onRun(action)
  }

  const needsChoice = card.choose === true && stage.modes.length > 0
                                                 
                                                                          
                                                                              
                                                                               
                                                                            
                                                                            
                                                                           
                                                                         
  const chosen = card.choose !== true || stage.mode !== ''
                                                              
                                                                            
                                                                              
                                                                           
                                                                         
                                                       
                                                                     
                                                                               
                                                                             
                                                                               
                                                                             
                                                     

                                                                               
                                                                               
                                                                               
                                                          
                                                                          
  const probe = card.action

                                       
                                                                         
                                                                             
                                                                            
                                                         

                                                                                
                                                                            
                                                                              
                                                                               
  const asked = card.fields.filter((one) => !one.optional)

                                                                               
                                                                             
                                    
                                                                             
                                                        

                                                                            
                                                                             
                                                                            
                                                                           
                        
  const rows = ahead !== null ? ahead.rows : card.checks

  const tone = rows.some((c) => c.severity === 'fail')
    ? 'trouble'
    : done || rows.some((c) => c.severity === 'ok') ? 'ok' : 'attention'

                                                                      
                                                                           
                                                                         
                                                                              
                                                                             
                                                                        
                                                                              
                                                  
  const fix = done
    ? []
    : rows.map((one) => one.fix).filter((one) => one !== '')
  const busyNow = busy !== ''
  const dirty = Object.keys(draft).length > 0
                                                                         
                                                                            
                         
  const cardSays = card.headline !== ''
    ? card.headline
    : rows.length === 1 ? (rows[0]?.value ?? '') : ''

                                                                           
                                                                             
                                                                         
                                                                           
                                                                            
                                                                            
                                                                              
                                                                              
                                                                               
                                                                            
                                                                            
                                                                             
                                                                           
                                           
  const exposureWarn = rows.find((one) => one.id === 'renderer.exposure')?.value ?? ''

                                                                   
                                                                             
                                                                          
                                                                       
                                                                         
                                                                             
                                                                           
                                                                              
                           
                                                                         
                                                                         
                                                                          
  const untouched = asked.length > 0
    && asked.every((one) => one.state === 'not set' && one.value === '')
  const showStatus = chosen && (done || !untouched || acted)

                                                                           
                                                                              
                                                                              
                      
                                                                              
                                                                       
  const answered = asked.length === 0
    ? rows.every((one) => one.severity !== 'fail')
    : asked.every((one) => one.state === 'set')

                                                                            
                                                                               
                                                                           
                                              
  const spends = probe !== undefined && probe.danger

                                                    
                                                                             
                                                                          
                                                                           
                                                                             
                                                                         
  const answering = asking && ahead === null
  const refused = ahead !== null && rows.some((one) => one.severity === 'fail')
                                                                         
                                                                            
                                                                
  const explains = card.id === 'renderer.disk' || card.id === 'renderer.setup'
                                                                            
                                                                              
                                                                              
                                                                            
                                                                         
                                                                            
                      
  const isWriterCard = card.stage === 'writer'
                                                                             
                                                                          
                                                                               
                                                  
  const held = card.id.startsWith('renderer.') && !explains && (answering || refused)

  const blocked = spends && ahead !== null && !ahead.ready
  const blockedWhy = held
    ? (answering
        ? 'Checking.'
        : rows.find((one) => one.severity === 'fail')?.value ?? '')
    : ''

  const forward = !chosen
    ? null
    : dirty
      ? {
                                                                     
                                                                        
                                                                         
                                                                              
                                                          
            label: probe !== undefined ? probe.label.toUpperCase() : 'SAVE',
            run: () => saveNow(draft, probe),
            off: busyNow || readOnly,
        }
                                                                                              
                                                                                                       
      : probe !== undefined && (isWriterCard ? !writerTested : (!answered || (probe.kind === 'render' && !done)))
        ? {
            label: probe.label.toUpperCase(),
            run: () => runNow(probe),
            off: !probe.enabled || busyNow || readOnly,
          }
        : spends && ahead?.completed !== true
          ? {
              label: probe.label.toUpperCase(),
              run: () => runNow(probe),
              off: !probe.enabled || busyNow || readOnly || blocked || asking,
            }
                                                                             
                                                                            
                                                  
          : { label: isWriterCard && writerLast ? 'DONE' : 'CONTINUE', run: onNext, off: held }

  return (
    <Frame
      notice={notice}
      step={step}
      of={of}
      eyebrow={card.eyebrow}
      question={card.question}
      version={version}
                                                                             
                                                                            
                                                                               
                                                                              
                                                       
      footer={
        <>
          {onBack !== undefined && (
            <button type="button" style={button('quiet')} onClick={onBack}>
              BACK
            </button>
          )}

          {chosen && !done && blockedWhy !== '' && (
            <span style={{ font: `13px ${type.ui}`, color: ink(0.42) }}>
              {blockedWhy}
            </span>
          )}

          {chosen && !done && probe !== undefined && !probe.enabled && probe.disabled_reason !== '' && (
            <span style={{ font: `13px ${type.ui}`, color: ink(0.42) }}>
              {probe.disabled_reason}
            </span>
          )}

          {forward !== null && (
            <button
              type="button"
              disabled={forward.off || moving}
              onClick={forward.run}
              className={busyNow || moving ? 'onboard-pressed' : undefined}
              style={{
                ...button('forward', forward.off),
                marginLeft: 'auto',
                cursor: busyNow || moving ? 'wait' : 'pointer',
              }}
            >
              {busyNow ? 'WORKING…' : forward.label}
            </button>
          )}
        </>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
        {needsChoice && (
          <Choice
            options={stage.modes.map((one) => ({
              id: one.id,
              label: one.label,
              detail: one.detail,
              note: one.note,
              unavailable: one.unavailable,
                                                                              
                                                                             
                                                                             
                                                                      
              warn: one.id === 'rented' ? (stage.rent_blocked ?? '') : (one.warn ?? ''),
            }))}
            chosen={stage.mode}
            onPick={choose}
            busy={busyNow || readOnly}
          />
        )}

        {chosen && !done && asked.map((field) => (
          <Entry
            key={field.name}
            label={field.label}
            value={draft[field.name] ?? field.value}
            onChange={(value) => setDraft((was) => ({ ...was, [field.name]: value }))}
            placeholder={field.placeholder}
                                                                           
                                                                         
                                                                          
                                                                            
                                                                          
                                                                             
                                                                          
            secret={field.secret}
            where={field.where}
            stored={field.secret && field.state === 'set'}
            onReset={field.secret && field.state === 'set'
              ? () => saveNow({ [field.name]: '' })
              : undefined}
            autoFocus={asked.length === 1}
            envName={field.name}
            shadowed={field.shadowed}
          />
        ))}

        {                                                              
                                                                         
                                                                        
                                                                            
                                                                             
                                                                 }
        {asking && ahead === null && (
                                                                            
                                                                           
                                                    
          <Waiting
            says={card.id === 'renderer.civitai'
              ? 'Asking Civitai and HuggingFace'
              : card.id === 'renderer.disk' || card.id === 'renderer.setup' ? 'Working out what is needed'
              : 'Asking RunPod'}
            since={0}
          />
        )}

        {!busyNow && showStatus && rows.length > 1 && !(asking && ahead === null) && (
          <Rows rows={rows} />
        )}

        {busyNow && <Waiting says={says} since={0} />}

        {                                                                     
                                                                         
                                                                             
                                                                 }
        {!busyNow && foreignConfirm != null && (
          <ForeignConfirm
            rows={foreignConfirm.rows}
            busy={foreignConfirm.busy}
            onConfirm={foreignConfirm.onConfirm}
            onCancel={foreignConfirm.onCancel}
          />
        )}

        {                                                               
                                                                            
                                                                             
                                                                             
                                                                           
                                                                               
                                                                       }
        {                                                                  
                                                                          
                                                                            
                                                                         
                                                                  }
        {                                                                
                                                                              
                                                                     }
        {!busyNow && showStatus && said === '' && cardSays !== '' && (
          <Status tone={tone}>
            {cardSays}
            {fix[0] !== undefined && fix[0] !== '' && (
              <span
                style={{
                  display: 'block',
                  marginTop: 7,
                  color: ink(0.58),
                                                                              
                                                                            
                                                                            
                                                                              
                                                                           
                                                                               
                  whiteSpace: 'pre-wrap',
                }}
              >
                {fix[0]}
              </span>
            )}
          </Status>
        )}

        {                                                             
                                                                            
                                                                            
                                                                            
                                                                            
                                                                                }
        {!busyNow && exposureWarn !== '' && (
          <Status tone="attention">{exposureWarn}</Status>
        )}

        {frame !== '' && card.stage === 'first' && (
          <img
            src={`/media/${frame}`}
            alt=""
            style={{
              maxWidth: MEASURE,
              width: '100%',
              borderRadius: 3,
              border: `1px solid ${ink(0.14)}`,
            }}
          />
        )}

        {                                                                   
                                                                          
                                                                              }
        {!busyNow && said !== '' && (
          <Trouble said={said} fetchReport={fetchReport} />
        )}

      </div>
    </Frame>
  )
}

                                                                                

                                                                        
  
                                                                               
                                                                           
                                                                              
                                                                          
          
   
function Welcome({ onBegin, loading, version }: { onBegin: () => void, loading: boolean, version: string }) {
  return (
    <Frame
      step={0}
      of={4}
      eyebrow="FIRST RUN"
      question="Make one character, in every shot."
      version={version}
      lede="Castmaker gives you hero shots of a character that actually look like the same person, without learning anything technical. You describe them once and Castmaker keeps them."
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 26 }}>
        <div style={{ font: `15px/1.75 ${type.ui}`, color: ink(0.56), maxWidth: '50ch' }}>
          Setting up takes four short steps. We look at this computer, you say
          what draws the pictures, we check it has what it needs, and then you
          make your first one.
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap' }}>
          <button type="button" autoFocus style={button('forward')} onClick={onBegin}>
            BEGIN
          </button>
          {loading && (
            <span style={{ font: `13px ${type.machine}`, color: ink(0.38) }}>
              Checking this computer while you read
            </span>
          )}
        </div>
      </div>
    </Frame>
  )
}

function Reading({ version }: { version: string }) {
  return (
    <Frame
      step={1}
      of={4}
      eyebrow="FIRST RUN"
      question="Looking at this computer"
      version={version}
    >
      <Waiting says="Checking Python, the library and the renderer" since={0} />
    </Frame>
  )
}

function Unreachable({ said, onRetry, version }: { said: string, onRetry: () => void, version: string }) {
  return (
    <Frame
      step={1}
      of={4}
      eyebrow="NOT ANSWERING"
      question="Castmaker is not running"
      version={version}
      lede={said}
      footer={
        <button type="button" style={button('forward')} onClick={onRetry}>
          TRY AGAIN
        </button>
      }
    >
      <div style={{ font: `14px/1.7 ${type.machine}`, color: ink(0.5) }}>
        Open a terminal in the Castmaker folder, run <span style={{ color: ink(0.85) }}>npm start</span>,
        then try again.
      </div>
    </Frame>
  )
}

const smallButton = (off: boolean) => ({ ...button('quiet', off), padding: '8px 14px', fontSize: 11 })

function Connections({ lines, version, onStudio, onChange }: {
  lines: Line[]
  version: string
  onStudio?: () => void
  onChange: (index: number) => void
}) {
  const [checking, setChecking] = useState('')
  const [found, setFound] = useState<Record<string, Check[]>>({})
  const check = async (line: Line) => {
    setChecking(line.id)
    try {
      const rows = await line.check()
      setFound((was) => ({ ...was, [line.id]: rows.length > 0 ? rows : [checkRow(line.id, line.label, 'warn', 'Nothing could be checked from here.')] }))
    } catch (cause) {
      setFound((was) => ({ ...was, [line.id]: [checkRow(line.id, line.label, 'fail', cause instanceof Refused ? cause.said : 'That did not work.')] }))
    } finally {
      setChecking('')
    }
  }
  return (
    <Frame
      step={4}
      of={4}
      eyebrow="CONNECTIONS"
      question="Everything is connected."
      version={version}
      footer={
        <button type="button" style={button('forward', onStudio === undefined)} disabled={onStudio === undefined} onClick={() => onStudio?.()}>
          BACK TO STUDIO
        </button>
      }
    >
      <div style={{ display: 'flex', flexDirection: 'column' }}>
        {lines.map((line) => (
          <div key={line.id} data-line={line.id} style={{ padding: '14px 0', borderTop: `1px solid ${ink(0.1)}` }}>
            <div style={{ display: 'grid', gridTemplateColumns: '96px 1fr auto auto', gap: 14, alignItems: 'center' }}>
              <span style={eyebrow}>{line.label}</span>
              <span style={{ font: `14px/1.5 ${type.ui}`, color: ink(0.85) }}>{line.value}</span>
              <button type="button" style={smallButton(checking !== '')} disabled={checking !== ''} onClick={() => void check(line)}>
                {checking === line.id ? 'CHECKING…' : 'CHECK'}
              </button>
              {line.change >= 0
                ? <button type="button" style={smallButton(false)} onClick={() => onChange(line.change)}>CHANGE</button>
                : <span />}
            </div>
            {found[line.id] !== undefined && <div style={{ marginTop: 10 }}><Rows rows={found[line.id]!} /></div>}
          </div>
        ))}
      </div>
    </Frame>
  )
}

function Finished({ ladder, frame, onWriter, onStudio, disk, version }: {
  ladder: Ladder
  frame: string
  onWriter: () => void
  onStudio?: () => void
  disk: string
  version: string
}) {
  const writerDone = ladder.writer_tested === true
                                                                             
                                                                           
                                                                             
                                                                         
                                                                            
                                        
  const shown = frame !== ''
    ? frame
    : (ladder.stages.find((one) => one.id === 'first')?.frame ?? '')
  const opening = useOpenStudio(onStudio, () => freshStudioStart(disk !== '' ? disk : 'finished'))
                                                                            
                                                                            
                                                                             
                                     
  return (
    <Frame
      step={4}
      of={4}
      eyebrow="DONE"
      question="Castmaker is set up."
      version={version}
      lede="That picture came out of the renderer you pointed it at."
                                                                  
                                                                     
                                                                         
                                                                             
                                                                          
                                                                              
                                       
      footer={
        <>
          {!writerDone && (
            <button type="button" style={button('forward')} onClick={onWriter}>
              SET UP THE WRITER
            </button>
          )}
          <button
            type="button"
            style={button(writerDone ? 'forward' : 'quiet')}
            disabled={opening.busy || onStudio === undefined}
            onClick={() => void opening.open()}
          >
            {opening.busy ? 'PREPARING STUDIO…' : 'OPEN STUDIO'}
          </button>
          {opening.error !== '' && <span role="alert" style={{ font: `13px ${type.ui}`, color: ink(0.7) }}>{opening.error}</span>}
        </>
      }
    >
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 28, alignItems: 'flex-start' }}>
      {shown !== '' && (
        <img
          src={`/media/${shown}`}
          alt=""
          style={{
            flex: '0 1 240px',
            width: 240,
            maxWidth: '100%',
            height: 'auto',
            borderRadius: 3,
            border: `1px solid ${ink(0.14)}`,
            background: ground.sunk,
          }}
        />
      )}
      <div
        style={{
          flex: '1 1 280px',
          font: `14px/1.7 ${type.ui}`,
          color: ink(0.5),
          transition: `opacity 200ms ${ease}`,
          display: 'flex',
          flexDirection: 'column',
          gap: 14,
        }}
      >
        {!writerDone && (
          <span>
            The writer still needs your OpenRouter key. SET UP THE WRITER asks for it.
          </span>
        )}
        <span>Your renderer is connected. Open Studio to create characters, scenes and images. Your library stays on this computer.</span>
        <span>
          Castmaker runs in the terminal where you started setup. Keep that terminal open while you work, because closing it stops Castmaker.
          Next time, open a terminal in the Castmaker folder and run <span style={{ font: `13px ${type.machine}`, color: ink(0.85) }}>npm start</span>.
        </span>
        <span>
          While the machine is up, keep it busy. Start several characters or sets at once, because a stopped machine bills its start-up again when you come back.
        </span>
        <span>
          The pill at the bottom right shows the machine. Stop it there when you finish. It also stops itself when nobody is using it.
        </span>
        <span>
          <a href="/docs/user-guide/cheat-sheet/" target="_blank" rel="noopener noreferrer" style={{ color: ink(0.85) }}>The cheat sheet</a> lists every command and where your library is kept.
        </span>
      </div>
      </div>
    </Frame>
  )
}
