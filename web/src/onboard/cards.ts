                                                                 
  
                                    
                                                
  
                                                                          
                                                          
  
                                                                       
                                                                          
                                                          
  
                                                                              
                                                
                                                                              
                                                                               
                                                                              
                                                                             
                                                                       
                                                                            
                                                                               
                              
  
                                                                               
                                                                        
  
                                                                              
                                                               
                                                                              
                                                                             
                                                                              
                                                                   
   
import type { Action, Check, Field, Ladder, Stage } from './wire.ts'

                                                               
export interface Card {
                                                                                  
  id: string
                                                                        
  stage: string
                                           
  eyebrow: string
                                                                
  question: string
                                                           
  fields: Field[]
                                                                                
  checks: Check[]
                                                                      
  headline: string
                                                                            
  action?: Action
                                                                              
  choose?: boolean
}

const KEEP = (stage: Stage, ids: string[]): Check[] =>
  ids.map((id) => stage.checks.find((one) => one.id === id))
    .filter((one): one is Check => one !== undefined)

const FIELD = (stage: Stage, name: string): Field[] =>
  stage.fields.filter((one) => one.name === name)

const ACT = (stage: Stage, id: string): Action | undefined =>
  stage.actions.find((one) => one.id === id)

                                                                            
export function cardsFor(ladder: Ladder): Card[] {
  const byId = new Map(ladder.stages.map((one) => [one.id, one]))
  const out: Card[] = []

  const machine = byId.get('machine')
  if (machine !== undefined) {
    out.push({
      id: 'machine',
      stage: 'machine',
      eyebrow: machine.label,
      question: machine.question,
      fields: [],
      checks: [],
      headline: machine.headline,
    })
  }

  const writer = byId.get('writer')
  const writerCard: Card | undefined = writer === undefined ? undefined : {
    id: 'writer.key',
    stage: 'writer',
    eyebrow: writer.label,
    question: ladder.writer_tested === true ? 'The writer is ready.' : 'What is your OpenRouter key?',
    fields: FIELD(writer, 'WRITER_API_KEY'),
    checks: [],
    headline: ladder.writer_tested === true ? 'The writer answered its test.' : '',
    action: ACT(writer, 'probe_writer'),
  }
  const renderer = byId.get('renderer')
  if (renderer !== undefined) {
    out.push({
      id: 'renderer.choose',
      stage: 'renderer',
      eyebrow: renderer.label,
      question: renderer.question,
      fields: [],
      checks: [],
      headline: '',
      choose: true,
    })

    if (renderer.mode === 'local') {
      out.push({
        id: 'renderer.address',
        stage: 'renderer',
        eyebrow: renderer.label,
        question: 'Where is your ComfyUI?',
        fields: FIELD(renderer, 'COMFY_URL'),
                                                                             
                                                                             
                                                         
        checks: KEEP(renderer, ['renderer.exposure']),
        headline: renderer.headline,
        action: ACT(renderer, 'probe_renderer'),
      })
    }

    if (renderer.mode === 'rented') {
      out.push({
        id: 'renderer.civitai',
        stage: 'renderer',
        eyebrow: renderer.label,
        question: 'What is your Civitai token?',
        fields: FIELD(renderer, 'CIVITAI_TOKEN'),
                                                                         
                                                         
        checks: [
          ...KEEP(renderer, ['renderer.downloads']),
          ...renderer.checks.filter((one) => one.id.startsWith('renderer.file.')),
          ...KEEP(renderer, ['renderer.checked']),
        ],
        headline: '',
        action: ACT(renderer, 'recheck'),
      })
                                                                              
                                                                        
                                                                           
                                                                             
                                      
                                                                     
                                                                             
                                                                           
                                                                            
                                                                         
                                                                          
                                           
                                                                                             
                                                                                                
                                                                                 
      if (writerCard !== undefined) out.push(writerCard)
      out.push({
        id: 'renderer.runpod',
        stage: 'renderer',
        eyebrow: renderer.label,
        question: 'What is your RunPod key?',
        fields: FIELD(renderer, 'RUNPOD_API_KEY'),
                                                                              
                                                                             
                                                     
                                                                          
                                                                            
                                                          
        checks: KEEP(renderer, ['renderer.release', 'renderer.credit', 'renderer.rights', 'renderer.checked']),
        headline: '',
        action: ACT(renderer, 'recheck'),
      })
      const setUp = ACT(renderer, 'set_up_renderer')
      const resting = setUp === undefined && renderer.state === 'done'
      out.push({
        id: 'renderer.setup',
        stage: 'renderer',
        eyebrow: renderer.label,
        question: setUp !== undefined ? `${setUp.label}.` : resting ? 'Your disk is ready.' : 'Set up the renderer.',
        fields: [],
        checks: KEEP(renderer, ['renderer.drive', 'renderer.price', 'renderer.disk.foreign']),
        headline: resting ? renderer.headline : '',
        action: setUp,
      })
    }
  }

  for (const id of ['stocked', 'first']) {
    const stage = byId.get(id)
    if (stage === undefined) continue
    if (id === 'stocked' && renderer?.mode === 'local' && ladder.local !== undefined && ladder.local !== null) {
      // Your own ComfyUI: can its card run Krea 2 (LocalComfy.tsx LocalCard), before the approval.
      out.push({ id: 'local.card', stage: id, eyebrow: stage.label, question: '', fields: [], checks: [], headline: '' })
    }
    out.push({
      id,
      stage: id,
      eyebrow: stage.label,
      question: stage.question,
                                                                        
                                                                           
                                                                             
                                                                       
                                                                
      fields: stage.fields.filter((one) =>
        !one.optional || (one.name === 'COMFY_MODELS_DIR' && one.needed === true)
        || (one.name === 'CIVITAI_TOKEN' && byId.get('renderer')?.mode === 'local')),
                                                                              
                                                                
      checks: stage.checks.length > 1 ? stage.checks : [],
      headline: stage.headline,
      action: stage.actions.find(
        (one) => one.kind === 'render' || one.kind === 'task') ,
    })
  }

                                            
                                                                           
                                                                              
                                                                              
                                                                          
                                                                        
                                                                              
                                                   
     
  if (writerCard !== undefined && !out.includes(writerCard)) out.push(writerCard)
  return out
}

                                                                             
                                                                               
                                                                               
                     
export function markFor(cards: Card[], at: number): { step: number, of: number } {
                                                                             
                                                                           
                                                                            
                                                                               
  const stages: string[] = []
  for (const card of cards) {
    if (card.stage === 'writer') continue
    if (!stages.includes(card.stage)) stages.push(card.stage)
  }
  const here = cards.slice(0, at + 1).reverse().find((one) => one.stage !== 'writer')
  if (cards[at] === undefined || here === undefined) {
    return { step: stages.length, of: stages.length }
  }
  return {
    step: stages.indexOf(here.stage) + 1,
    of: stages.length,
  }
}
