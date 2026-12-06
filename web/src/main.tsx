                                                                           
  
                  
  
                                                                             
                                                
  
                                                                      
  
                                                                              
                                                         
                                                                              
                                                                             
                                                                       
                                                                             
                                                                              
                                                                            
                         
  
                                                                           
                                                                     
                                                                              
                                                                              
                     
  
                                                                              
                                                                      
                                                                              
                                                                               
                                                                              
                                                                               
                                                                             
                                                                             
                                                                   
   
import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Onboard } from './onboard/Onboard.tsx'
import { CatalogStudio } from './catalog/index.tsx'
import { Boundary } from './Boundary.tsx'
import { MachinePill, WIDE } from './MachinePill.tsx'
import { BugButton } from './BugReport.tsx'
import { api } from './api.ts'
import { isSettled } from './onboard/earned.ts'
import type { JobState, Ladder } from './onboard/wire.ts'
import { installCore } from './i18n.ts'
import { knownVersion, shapeOf, startTracing, trace } from './trace.ts'
import { CREAM, GROUND, sans } from './ui.ts'

const host = document.getElementById('root')
if (host === null) {
  throw new Error(
    'index.html has no #root element, so there is nowhere to mount. That is a ' +
    'build problem rather than a configuration one.',
  )
}

document.body.style.background = GROUND
document.body.style.color = CREAM
document.body.style.font = `14px ${sans}`
document.body.style.margin = '0'

                                                                
                                                                             
                                                                             
                                                                              
                                                                           
                                                  
void startTracing().then((where) => {
                                                                            
                                                                             
                       
  if (where !== '') console.info(`Castmaker trace: ${where}`)
})

                                                                              
                                                                         
                                                                          
                                                                       
                                                                             
                                                                              
const root = createRoot(host, {
  onUncaughtError: (error, info) => {
    trace('react_uncaught', {
      ...shapeOf(error),
      components: String(info.componentStack ?? '').slice(0, 4000),
    })
  },
  onCaughtError: (error, info) => {
    trace('react_caught', {
      ...shapeOf(error),
      components: String(info.componentStack ?? '').slice(0, 4000),
    })
  },
})
type Screen = 'setup' | 'studio'
function currentScreen(): Screen {
  const query = new URLSearchParams(window.location.search)
  return query.get('view') === 'studio' ? 'studio' : 'setup'
}

                                                                              
                                                                       
                                                                            
                                                                         
function writerEntry(): boolean {
  return window.location.hash === '#writer'
}

                                                                           
                                                                         
                                                                             
                                                                          
                                                   
const WALK_STAGES = ['machine', 'renderer', 'stocked', 'first'] as const

function allWalkStagesSettled(ladder: Ladder): boolean {
  const byId = new Map(ladder.stages.map((one) => [one.id, one]))
  return WALK_STAGES.every((id) => isSettled(byId.get(id)))
}

                                                                               
                                                                           
                                                                         
                                                                  
                                                            
const HEARTBEAT_MS = 5 * 60 * 1000
                                                                                               
const IDLE_WINDOW_MS = 14 * 60 * 1000
let heartbeatArmed = false

function startHeartbeat(): () => void {
  if (heartbeatArmed) return () => undefined
  heartbeatArmed = true
                                                                                                
                                                                                               
                                                                                
  let usedAt = Date.now()
  const used = (): void => { usedAt = Date.now() }
  for (const kind of ['pointerdown', 'keydown', 'wheel'] as const) window.addEventListener(kind, used, { passive: true })
  const beat = async (): Promise<void> => {
                                                                       
                                                                       
                                                                             
    if (document.visibilityState !== 'visible') return
    let working = false
    try {
      const active = await api.get<unknown>('/api/studio/jobs?active=1')
      const jobs = (active as { jobs?: { state?: string }[] } | null)?.jobs ?? []
      working = jobs.some((one) => one.state === 'queued' || one.state === 'running')
    } catch {
      working = false
    }
    if (!working && Date.now() - usedAt > IDLE_WINDOW_MS) return
    void api.post('/api/setup/pod/lease', {}).catch((cause: unknown) => {
                                                                            
                                                                         
                                                                            
                                 
      trace('heartbeat_failed', shapeOf(cause))
    })
  }
  const id = window.setInterval(() => { void beat() }, HEARTBEAT_MS)
  return () => { window.clearInterval(id); heartbeatArmed = false }
}

function Application() {
  const [screen, setScreen] = useState<Screen>(currentScreen)
  const [entry, setEntry] = useState<'writer' | null>(() => (writerEntry() ? 'writer' : null))
  const [cameFrom, setCameFrom] = useState<'studio' | 'renderer' | null>(null)
  const [arrived, setArrived] = useState(false)

  useEffect(() => {
    const update = () => setScreen(currentScreen())
    window.addEventListener('popstate', update)
    return () => window.removeEventListener('popstate', update)
  }, [])

  useEffect(() => startHeartbeat(), [])

  const navigate = (next: Screen) => {
    const url = new URL(window.location.href)
    url.searchParams.delete('view')
    if (next === 'studio') url.searchParams.set('view', 'studio')
                                                                          
                                                                        
    if (url.hash === '#writer') url.hash = ''
    window.history.pushState(null, '', url)
    setEntry(null)
    setScreen(next)
  }

                                                                              
                                                                      
                                                                           
                                                                           
                                                                            
                                                                 
  useEffect(() => {
    if (entry === 'writer') return
    if (new URLSearchParams(window.location.search).has('view')) return
    let alive = true
    void api.get<Ladder>('/api/setup/ladder')
      .then(async (ladder) => {
        if (!alive) return
        if (!allWalkStagesSettled(ladder)) return
        const jobs = await Promise.all((ladder.jobs ?? []).map((kind) => api.get<JobState>(`/api/setup/job/${kind}`)))
        if (alive && !jobs.some((one) => one.running)) navigate('studio')
      })
      .catch(() => undefined)
    return () => { alive = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

                                                                                
                                                                            
                                                                  
                                                                               
                                                                              
                                                                               
                                                   
  const renderScreen = () => {
    if (entry === 'writer') return <Onboard entry="writer" onStudio={() => navigate('studio')} />
    if (screen === 'studio') {
      return <CatalogStudio onSetup={(target) => { setCameFrom(target ?? 'studio'); navigate('setup') }} />
    }
    return <Onboard cameFrom={cameFrom} onStudio={() => { setArrived(true); navigate('studio') }} />
  }
  const studio = entry !== 'writer' && screen === 'studio'
  return <>
    <MachinePill screen={studio ? 'studio' : 'setup'} arrived={arrived} onArrived={() => setArrived(false)}
      onSetup={() => { setCameFrom('renderer'); navigate('setup') }} />
    <BugButton right={`calc(${WIDE} + 22px)`} />
    {                                                                      
                                                                            }
    <style>{`.castden-screen--studio > div { height: 100vh !important; height: 100dvh !important; }
.castden-screen--setup { display: flex; flex-direction: column; height: 100vh; height: 100dvh; overflow-y: auto; }
@media (max-width: 1599px) { .machine-frame-2, .machine-frame-3 { display: none; } }
@media (max-width: 1319px) { .machine-frame-1 { display: none; } }
@media (max-width: 1199px) { .machine-frames { display: none; } }
@media (max-width: 720px) { .machine-pill-detail { display: none; } .machine-frames { display: none; } .machine-pill { bottom: 44px !important; } .machine-bug { bottom: 44px !important; } .machine-panel { bottom: 88px !important; } }`}</style>
    <div className={studio ? 'castden-screen--studio' : 'castden-screen--setup'}>
      {renderScreen()}
    </div>
  </>
}
const draw = (): void => {
  root.render(
    <StrictMode>
      <Boundary version={knownVersion()}>
        <Application />
      </Boundary>
    </StrictMode>,
  )
}

draw()

                                                                             
                                                         
void api
  .get<Record<string, string>>('/api/locale/core')
  .then((table) => {
    installCore(table)
    draw()
  })
  .catch(() => undefined)
