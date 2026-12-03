                                                                
  
                                                                    
                          
               
  
                                                                          
                                                                             
                                                    
  
                                                                              
  
                                                                              
                                             
                                                                              
                                                                              
                                                                               
                                                                           
                                                                     
                                                                               
                
  
                                                                             
                                                                             
                                                                
  
                                                                              
                                  
                                                                              
                                                                            
                                                                           
                                                                           
                                                                              
                                        
  
                                                                          
                                                                      
   
import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { MEASURE, STEP_MS, brass, ease, eyebrow, ground, ink, type } from './look.ts'

                                                                 
  
                                                                             
                                                                            
                                                                           
                                                                           
   
const PRESSED_CSS = `
  @keyframes onboard-breathe {
    0%, 100% { opacity: 1; }
    50%      { opacity: .58; }
  }
  .onboard-pressed { animation: onboard-breathe 900ms ease-in-out infinite; }
  @media (prefers-reduced-motion: reduce) {
    .onboard-pressed { animation: none; opacity: .7; }
  }
`

export function Frame({ step, of, eyebrow: label, question, lede, children, footer, version, notice }: {
  step: number
  of: number
  eyebrow: string
  question: string
  lede?: string
  children: ReactNode
  footer?: ReactNode
  version?: string
  notice?: ReactNode
}) {
                                                                        
                                                                          
                                                                           
                                        
  const [shown, setShown] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  useEffect(() => {
    setShown(false)
    root.current?.parentElement?.scrollTo(0, 0)
    const frame = requestAnimationFrame(() => setShown(true))
    return () => cancelAnimationFrame(frame)
  }, [question])

  return (
    <div
      ref={root}
      style={{
        flex: '1 0 auto',
        boxSizing: 'border-box',
        background: ground.base,
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        padding: '0 28px 56px',
      }}
    >
      <style>{PRESSED_CSS}</style>
      <Marks step={step} of={of} />

      <main
        style={{
          width: '100%',
          maxWidth: MEASURE,
          flex: '1 0 auto',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'center',
                                                                               
                                                                         
                                                                      
                                                                          
                                                                       
                       
          padding: '32px 0 0',
          opacity: shown ? 1 : 0,
          transform: shown ? 'none' : 'translateY(10px)',
          transition: `opacity ${STEP_MS}ms ${ease}, transform ${STEP_MS}ms ${ease}`,
        }}
      >
        {notice}
        <div style={eyebrow}>{label}</div>

        <h1
          style={{
            font: `400 clamp(28px, 4.4vw, 40px)/1.16 ${type.read}`,
            color: ink(0.95),
            letterSpacing: '-.015em',
            margin: '20px 0 0',
            textWrap: 'balance',
          }}
        >
          {question}
        </h1>

        {lede !== undefined && lede !== '' && (
          <p
            style={{
              font: `16px/1.65 ${type.ui}`,
              color: ink(0.6),
              margin: '18px 0 0',
              maxWidth: '52ch',
            }}
          >
            {lede}
          </p>
        )}

        <div style={{ marginTop: 40 }}>{children}</div>
      </main>

      {footer !== undefined && (
        <footer
          style={{
            width: '100%',
            maxWidth: MEASURE,
            paddingTop: 32,
            display: 'flex',
            gap: 14,
            alignItems: 'center',
            flexWrap: 'wrap',
          }}
        >
          {footer}
        </footer>
      )}

      {                                                            
                                                                             
                                                                             
                                                                           
                                                                               
                                                                           
                                                                              
                         }
      {version !== undefined && version !== '' && (
        <div
          style={{
            position: 'fixed',
            left: 14,
            bottom: 7,
            font: `10px ${type.machine}`,
            letterSpacing: '.08em',
            color: ink(0.4),
                                                                               
                                                                               
                                                                             
                                                                             
                                                                  
            userSelect: 'text',
            cursor: 'text',
            padding: '4px 6px',
          }}
          title="The commit the server process is running"
        >
          {version}
        </div>
      )}
    </div>
  )
}

                                                                   
function Marks({ step, of }: { step: number, of: number }) {
  return (
    <div
      role="progressbar"
      aria-valuenow={step}
      aria-valuemin={1}
      aria-valuemax={of}
      style={{ display: 'flex', gap: 7, padding: '34px 0 0' }}
    >
      {Array.from({ length: of }, (_, at) => {
        const n = at + 1
        const done = n < step
        const here = n === step
        return (
          <span
            key={n}
            style={{
              width: here ? 26 : 7,
              height: 3,
              borderRadius: 99,
              background: here ? brass : done ? ink(0.4) : ink(0.13),
              transition: `width 320ms ${ease}, background 320ms ${ease}`,
            }}
          />
        )
      })}
    </div>
  )
}

                                                     
  
                                                                          
                                                                             
                                                                               
                                                                              
   
export function Aside({ title, children }: { title: string, children: ReactNode }) {
  return (
    <details style={{ marginTop: 26 }}>
      <summary
        style={{
          ...eyebrow,
          cursor: 'pointer',
          listStyle: 'none',
          userSelect: 'none',
          display: 'inline-block',
          paddingBottom: 4,
          borderBottom: `1px solid ${ink(0.14)}`,
        }}
      >
        {title}
      </summary>
      <div
        style={{
          marginTop: 16,
          font: `12.5px/1.7 ${type.machine}`,
          color: ink(0.46),
          whiteSpace: 'pre-wrap',
          wordBreak: 'break-word',
        }}
      >
        {children}
      </div>
    </details>
  )
}
