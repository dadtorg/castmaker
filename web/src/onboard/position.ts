                                                                             
  
                                                          
                                                                                
  
                                                                               
                                                                               
                                           
  
                                                                               
                                                                          
  
                                                                                
                                              
                                                                                
                                                                               
                                                                        
                                                                 
  
                                                                             
                                                                                
                                                                                
                                                                                
                                                                              
             
  
                                                                             
                                                                          
                                              
  
                                                       
  
                                                                                
                                                           
                                                                                
                                                                                
                                                                              
                                                                               
                                                                            
                                                                                
                         
   

                                          
export interface StateFact {
  id: string
  group: string
  question: string
  because: string
  verdict: 'true' | 'false' | 'unknown'
  said: string
  needs: string[]
}

                                                          
export interface StateChange {
  fact: string
  action: string
  question: string
                                                                           
  todo: string
  because: string
  group: string
  cost: 'free' | 'bytes' | 'spends' | 'destroys'
  auto: boolean
  blocked: boolean
  refusal: string
  needs: Record<string, string>
  starts_hourly: number
  starts_monthly: number
  moves_gb: number
                                                                    
  confirm: string
}

export interface State {
  facts: StateFact[]
  groups: string[]
  plan: StateChange[]
                                                                   
  next: string
  complete: boolean
  unknown: string[]
  totals: { starts_hourly: number; starts_monthly: number; moves_gb: number }
  running: { pod: string; hourly: number; gpu: string } | null
  elsewhere: { name: string; hourly: number }[]
  asked_provider: boolean
                                                             
  observed_at?: number
  version: string
}

                                                                      
export interface Step {
  group: string
  facts: StateFact[]
  changes: StateChange[]
                                          
  done: boolean
                                                                                
  unknown: boolean
}

                                              
  
                                                                            
                                                                          
                            
   
export function stepsOf(state: State): Step[] {
  return state.groups.map((group) => {
    const facts = state.facts.filter((one) => one.group === group)
    return {
      group,
      facts,
      changes: state.plan.filter((one) => one.group === group),
      done: facts.length > 0 && facts.every((one) => one.verdict === 'true'),
                                                                            
                                                                           
                                                     
      unknown: facts.some((one) => one.verdict === 'unknown'),
    }
  })
}

                                                      
  
                                                                              
                                                                               
       
   
export function positionIn(state: State): number {
  const steps = stepsOf(state)
  if (state.next !== '') {
    const held = state.facts.find((one) => one.id === state.next)
    if (held !== undefined) {
      const at = steps.findIndex((one) => one.group === held.group)
      if (at >= 0) return at
    }
  }
                                                                              
                                                                              
                                                                           
                          

                                                                           
                                                                            
                                                                         
                          
  const stuck = steps.findIndex((one) => one.facts.length > 0 && !one.done)
  return stuck >= 0 ? stuck : Math.max(0, steps.length - 1)
}

                                                                           
  
                                                                                
                                                                             
                      
   
export function shownStep(state: State, looking: number | null): number {
  const steps = stepsOf(state)
  const here = positionIn(state)
  if (looking === null) return here
                                                                             
                                                                          
                                 
  return Math.max(0, Math.min(looking, here, steps.length - 1))
}

                                                                             
  
                                                                              
                                                                                
                                         
   
export function nextAction(state: State): StateChange | null {
  return state.plan.find((one) => !one.blocked) ?? null
}

                                                                        
                                                                              
                                                                            
                                                                           
  
                                                                         
  
                                                                          
                                                                 
  
                                                                          
                                                                       
                                                                        
                                                                             
                                                                            
                                                                           
                                                                              
                                                                               
                                                 
  
                                                                               
                                                                   
   
export function nothingToPress(state: State): string {
  if (nextAction(state) !== null) return ''
  const stuck = state.plan[0]
  if (stuck !== undefined) return `Nothing can be done from here yet. ${stuck.refusal}`
  const waiting = state.unknown
    .map((id) => state.facts.find((one) => one.id === id))
    .filter((one): one is StateFact => one !== undefined)
  if (waiting.length === 0) {
    return 'Nothing can be done from here yet. Nothing is waiting either, '
      + 'which means this build checked nothing.'
  }
                                                                          
                                                                             
  const named = waiting.slice(0, 2).map((one) => one.question).join('; ')
  const rest = waiting.length > 2 ? `; and ${waiting.length - 2} more` : ''
  return `Everything this build can act on here is done. ${waiting.length} `
    + `${waiting.length === 1 ? 'check' : 'checks'} could not be measured, so `
    + `this is not being called finished: ${named}${rest}. Each says why on `
    + 'its own row below.'
}

                                                        
export function needsWord(change: StateChange): boolean {
  return change.confirm !== ''
}

                                                                           
  
                                                                              
                                             
   
const usd = (value: unknown): string => (typeof value === 'number' && Number.isFinite(value) ? value.toFixed(2) : '—')

export function billing(state: State): string {
  const parts: string[] = []
  if (state.running !== null) {
    parts.push(`${state.running.pod} is running at $${usd(state.running.hourly)}/hr`)
  }
  for (const one of state.elsewhere) {
    parts.push(`${one.name} at $${usd(one.hourly)}/hr on another of your computers`)
  }
  return parts.join('. ')
}

                                                                                
                                                                         
                                                                                
                                                            
  
                                                                          
                                                                          
                          
  
                                                       
  
                                                                               
                                                                         
                                                                  
  
                                                                            
                                                                                
                                                                                
                                                                             
                                                                         
                                                                      
  
                                                                             
  
                                       
                                                                                
                                                                                
                                                      
                                                                              
                                                                             
  
                                                                
   
export type Standing = 'pass' | 'todo' | 'waiting' | 'wrong'

export function standingOf(fact: StateFact, state: State): Standing {
  if (fact.verdict === 'true') return 'pass'
  const change = state.plan.find((one) => one.fact === fact.id)
  if (fact.verdict === 'unknown') return 'waiting'
                             
  if (change !== undefined && !change.blocked) return 'todo'
  if (change !== undefined && change.blocked) return 'waiting'
  return 'wrong'
}

                                                                                 
export interface Tally {
  pass: number
  todo: number
  waiting: number
  wrong: number
  total: number
}

export function tallyOf(step: Step, state: State): Tally {
  const held: Tally = { pass: 0, todo: 0, waiting: 0, wrong: 0, total: step.facts.length }
  for (const one of step.facts) held[standingOf(one, state)] += 1
  return held
}

                                                                          
  
                                                                              
                                                                           
                                               
   
export function verdictLine(tally: Tally): { said: string; standing: Standing } {
  if (tally.total === 0) {
    return { said: 'Nothing is checked here by this build.', standing: 'waiting' }
  }
  if (tally.wrong > 0) {
    return {
      said: `${tally.wrong} of ${tally.total} need${tally.wrong === 1 ? 's' : ''} attention`,
      standing: 'wrong',
    }
  }
  if (tally.todo > 0) {
    return {
      said: `${tally.todo} thing${tally.todo === 1 ? '' : 's'} to do here`,
      standing: 'todo',
    }
  }
  if (tally.pass === tally.total) {
                                                                         
                                                                            
                                                                              
                               
    return {
      said: `All ${tally.total} checks pass`,
      standing: 'pass',
    }
  }
  return {
    said: `${tally.pass} of ${tally.total} pass, ${tally.waiting} not measured yet`,
    standing: 'waiting',
  }
}

                                                                         
  
                                                                              
                                                                            
                                      
   
export function measuredAgo(state: State, now: number): string {
  if (state.observed_at === undefined || state.observed_at <= 0) return ''
  const seconds = Math.max(0, Math.floor(now / 1000 - state.observed_at))
  if (seconds < 5) return 'checked just now'
  if (seconds < 90) return `checked ${seconds}s ago`
  return `checked ${Math.floor(seconds / 60)} min ago`
}
