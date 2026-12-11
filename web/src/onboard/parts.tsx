                                                                               
  
                                                     
  
                                                                               
                                                                            
                                 
  
                                                                              
                                                             
   
import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { brass, ease, ground, ink, sev, steadyAnchor, type } from './look.ts'

                                                                       
                                                
const STORED_MASK = '\u2022'.repeat(28)

                                                                        
  
                                                                             
                                                                             
                                                                               
                                                                          
                                                                        
                                               
   
export function Choice({ options, chosen, onPick, busy }: {
                                                                               
                                                                                
                                                                            
                                                                             
  options: {
    id: string
    label: string
    detail: string
    note?: string
    unavailable?: boolean
                                                                              
                                                                            
                                                                   
                                                      
    warn?: string
  }[]
  chosen: string
  onPick: (id: string) => void
  busy: boolean
}) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }} role="radiogroup">
      {options.map((option) => {
        const on = option.id === chosen
        const off = option.unavailable === true
        return (
          <button
            key={option.id}
            type="button"
            role="radio"
            aria-checked={on}
            aria-disabled={off || undefined}
            disabled={busy || off}
            onClick={() => { if (!off) onPick(option.id) }}
            style={{
              textAlign: 'left',
              display: 'grid',
              gridTemplateColumns: '18px 1fr',
              gap: 14,
              alignItems: 'start',
              padding: '16px 20px',
              borderRadius: 3,
              cursor: off ? 'default' : busy ? 'wait' : 'pointer',
              opacity: off ? 0.42 : 1,
              background: on ? ink(0.055) : 'transparent',
              border: `1px solid ${on ? ink(0.34) : ink(0.11)}`,
              transition: `background 200ms ${ease}, border-color 200ms ${ease}`,
            }}
          >
            <span
              aria-hidden
              style={{
                width: 15,
                height: 15,
                borderRadius: 99,
                marginTop: 3,
                border: `1px solid ${on ? brass : ink(0.28)}`,
                background: on ? brass : 'transparent',
                boxShadow: on ? `inset 0 0 0 3px ${ground.base}` : 'none',
                transition: `background 200ms ${ease}, border-color 200ms ${ease}`,
              }}
            />
            <span style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
              <span style={{ display: 'flex', alignItems: 'baseline', gap: 12, flexWrap: 'wrap' }}>
                <b style={{ font: `600 15px ${type.ui}`, color: ink(0.95) }}>
                  {option.label}
                </b>
                {option.note !== undefined && option.note !== '' && (
                  <span
                    style={{
                      font: `600 9.5px ${type.machine}`,
                      letterSpacing: '.16em',
                      textTransform: 'uppercase',
                      color: ink(0.4),
                    }}
                  >
                    {option.note}
                  </span>
                )}
              </span>
              <span style={{ font: `14px/1.6 ${type.ui}`, color: ink(0.56) }}>
                {option.detail}
              </span>
              {option.warn !== undefined && option.warn !== '' && (
                <span style={{ font: `13px/1.6 ${type.ui}`, color: sev.attention, whiteSpace: 'pre-wrap' }}>
                  {option.warn}
                </span>
              )}
            </span>
          </button>
        )
      })}
    </div>
  )
}

                                                                            
                                                                            
                                                                           
                                                           

                                                                            
                       
  
                                                                              
                                                                            
                                                                           
                                                                          
                                                                              
                                                                               
                                                                             
                                                                            
                                                                      
                                                           
   
export function RehearsalBanner() {
  return (
    <div
      role="status"
      style={{
        position: 'sticky',
        top: 0,
        zIndex: 50,
        textAlign: 'center',
        padding: '10px 16px',
        font: `600 12px ${type.machine}`,
        letterSpacing: '.04em',
        color: ground.base,
        background: brass,
      }}
    >
      Rehearsal. Nothing is rented and no model files are downloaded.
    </div>
  )
}

                                                                             
                                                                         
  
                                                                              
                                                                             
                                                                
   
export function ForeignConfirm({ rows, onConfirm, onCancel, busy }: {
  rows: { kind: string, id: string, name: string, monthly_usd: number }[]
  onConfirm: () => void
  onCancel: () => void
  busy: boolean
}) {
  return (
    <div style={{
      background: '#F4F1EA',
      color: '#20201D',
      borderRadius: 4,
      padding: '20px 22px',
      display: 'flex',
      flexDirection: 'column',
      gap: 14,
    }}>
      <div style={{ font: `600 12px ${type.machine}`, letterSpacing: '.14em',
                    textTransform: 'uppercase', color: '#8A6A1E' }}>
        Already on your account
      </div>
      <div style={{ font: `14px/1.6 ${type.ui}` }}>
        These disks exist on your RunPod account and were not made by this
        installation. A new disk adds its own monthly cost on top of them.
      </div>
      <ul style={{ margin: 0, padding: '0 0 0 18px', font: `13px/1.6 ${type.machine}` }}>
        {rows.map((row) => (
          <li key={row.id}>
            {row.name} ({row.id}) &middot; about ${row.monthly_usd.toFixed(2)} a month
          </li>
        ))}
      </ul>
      <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
        <button
          type="button"
          onClick={onConfirm}
          disabled={busy}
          style={{
            font: `600 11px ${type.machine}`,
            letterSpacing: '.14em',
            textTransform: 'uppercase',
            color: '#F4F1EA',
            background: '#20201D',
            border: 'none',
            borderRadius: 3,
            padding: '11px 18px',
            cursor: busy ? 'default' : 'pointer',
          }}
        >
          Create a separate disk
        </button>
        <button
          type="button"
          onClick={onCancel}
          disabled={busy}
          style={{
            font: `600 11px ${type.machine}`,
            letterSpacing: '.14em',
            textTransform: 'uppercase',
            color: '#20201D',
            background: 'transparent',
            border: '1px solid rgba(0,0,0,.28)',
            borderRadius: 3,
            padding: '11px 18px',
            cursor: busy ? 'default' : 'pointer',
          }}
        >
          Cancel
        </button>
        <a
          href="https://console.runpod.io/user/storage"
          target="_blank"
          rel="noreferrer noopener"
          style={{ font: `13px ${type.ui}`, color: '#5C5A54' }}
        >
          console.runpod.io/user/storage &rarr;
        </a>
      </div>
    </div>
  )
}

export function LastAttempt({ said, fetchReport, onDismiss }: {
  said: string
  fetchReport: () => Promise<{ text: string }>
  onDismiss: () => void
}) {
  const [copy, setCopy] = useState<'idle' | 'copied' | 'failed'>('idle')
  const small = {
    font: `600 9.5px ${type.machine}`,
    letterSpacing: '.15em',
    textTransform: 'uppercase' as const,
    color: ink(0.55),
    background: 'transparent',
    border: 'none',
    padding: 0,
    cursor: 'pointer',
  }
  return (
    <div role="status" style={{
      marginBottom: 32,
      paddingLeft: 14,
      borderLeft: `2px solid ${ink(0.16)}`,
      display: 'flex',
      flexDirection: 'column',
      gap: 7,
    }}>
      <span style={{ font: `13px/1.6 ${type.ui}`, color: ink(0.55) }}>
        The last attempt did not finish. {said}
      </span>
      <span style={{ display: 'flex', gap: 18 }}>
        <button
          type="button"
          style={small}
          onClick={() => {
            void fetchReport()
              .then((got) => navigator.clipboard.writeText(got.text))
              .then(() => setCopy('copied'))
              .catch(() => setCopy('failed'))
          }}
        >
          {copy === 'copied' ? 'Copied' : copy === 'failed' ? 'Could not copy' : 'Copy the details'}
        </button>
        <button type="button" style={small} onClick={onDismiss}>Dismiss</button>
      </span>
    </div>
  )
}

export function Trouble({ said, fetchReport }: {
  said: string
  fetchReport: () => Promise<{ text: string }>
}) {
  const [text, setText] = useState('')
  const [state, setState] = useState<'idle' | 'getting' | 'copied' | 'failed'>('idle')

  const copy = async () => {
    setState('getting')
    try {
      const got = text !== '' ? { text } : await fetchReport()
      setText(got.text)
      await navigator.clipboard.writeText(got.text)
      setState('copied')
    } catch {
                                                                              
                                                  
      setState('failed')
      if (text === '') {
        try { setText((await fetchReport()).text) } catch {                   }
      }
    }
  }

  return (
    <div style={{
      background: '#F4F1EA',
      color: '#20201D',
      borderRadius: 4,
      padding: '20px 22px',
      display: 'flex',
      flexDirection: 'column',
      gap: 14,
    }}>
      <div style={{ font: `600 12px ${type.machine}`, letterSpacing: '.14em',
                    textTransform: 'uppercase', color: '#8A2C1E' }}>
        Something went wrong
      </div>

      <div style={{ font: `14px/1.6 ${type.ui}`, whiteSpace: 'pre-wrap' }}>
        {said}
      </div>

      <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
        <button
          type="button"
          onClick={() => void copy()}
          disabled={state === 'getting'}
          style={{
            font: `600 11px ${type.machine}`,
            letterSpacing: '.14em',
            textTransform: 'uppercase',
            color: '#F4F1EA',
            background: '#20201D',
            border: 'none',
            borderRadius: 3,
            padding: '11px 18px',
            cursor: state === 'getting' ? 'default' : 'pointer',
          }}
        >
          {state === 'getting' ? 'Gathering'
            : state === 'copied' ? 'Copied'
            : 'Copy the details'}
        </button>
        <span style={{ font: `13px/1.5 ${type.ui}`, color: '#5C5A54' }}>
          {state === 'copied'
            ? 'On your clipboard. Paste it into a message.'
            : state === 'failed'
              ? 'This browser would not take it. Select the text below instead.'
              : 'Your keys are not included.'}
        </span>
      </div>

      {text !== '' && (
        <pre style={{
          font: `11.5px/1.55 ${type.machine}`,
          color: '#3A3833',
          background: '#EBE7DE',
          borderRadius: 3,
          padding: 14,
          margin: 0,
          maxHeight: 260,
          overflow: 'auto',
          whiteSpace: 'pre-wrap',
          wordBreak: 'break-word',
        }}>{text}</pre>
      )}
    </div>
  )
}

                                                                            
                                                         
  
                                                                          
                                                                           
                                                                            
                   
   
export function shadowedNote(envName: string, shadowed: string[], secret: boolean): string {
  if (shadowed.length === 0) return ''
  const named = shadowed.map((layer) =>
    layer === '.env' ? '.env' : layer === 'environment' ? 'shell environment' : layer)
  const layers = named.length === 1
    ? named[0]!
    : `${named.slice(0, -1).join(', ')} and ${named[named.length - 1]}`
  const noun = secret ? 'key' : 'value'
  return `A ${envName} in your ${layers} differs from the ${noun} saved here and is not used.`
}

                          
  
                                                                            
                                                                               
                                                                             
                                                                
   
export function Entry({ label, value, onChange, placeholder, secret, stored, onReset, hint, where, autoFocus, envName, shadowed }: {
  label: string
  value: string
  onChange: (value: string) => void
  placeholder: string
  secret?: boolean
                                                                          
                                                                                
  stored?: boolean
                                                                            
                                                                      
                                                          
  onReset?: () => void
  hint?: string
                                                                             
                                                                              
                                                
  where?: string
  autoFocus?: boolean
                                                                           
                                                                          
  envName?: string
                                                                               
  shadowed?: string[]
}) {
  const [focused, setFocused] = useState(false)
  return (
    <label style={{ display: 'flex', flexDirection: 'column', gap: 9 }}>
      <span
        style={{
          font: `600 10px ${type.machine}`,
          letterSpacing: '.2em',
          textTransform: 'uppercase',
          color: ink(0.4),
        }}
      >
        {label}
        {stored === true && (
                                                                           
                                                                            
                                                                           
                               
          <span style={{
            marginLeft: 10,
            color: brass,
            letterSpacing: '.16em',
          }}>
            SET
          </span>
        )}
      </span>
      {                                                 
                                                                           
                                                                            
                                                                             
                                                                           
                                                                             
                                                    }
      <div style={{ display: 'flex', gap: 10, alignItems: 'stretch' }}>
      <input
        type={secret === true ? 'password' : 'text'}
        value={stored === true ? STORED_MASK : value}
        readOnly={stored === true}
        autoFocus={autoFocus}
        placeholder={stored === true ? '' : placeholder}
        onChange={(event) => onChange(event.target.value)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        spellCheck={false}
        autoComplete="off"
        style={{
          font: `15px ${type.machine}`,
          color: ink(0.95),
          background: ground.sunk,
          border: `1px solid ${focused ? ink(0.62) : ink(0.13)}`,
          borderRadius: 3,
          padding: '15px 16px',
          outline: 'none',
          width: '100%',
                                                                             
                                                                            
                                                                           
                                                                           
                                                                              
                                                                               
                                                                              
                        
          boxSizing: 'border-box',
          transition: `border-color 180ms ${ease}`,
        }}
      />
      {onReset !== undefined && (
        <button
          type="button"
          onClick={onReset}
          style={{
            flexShrink: 0,
            font: `600 10px ${type.machine}`,
            letterSpacing: '.18em',
            textTransform: 'uppercase',
            color: ink(0.6),
            background: 'transparent',
            border: `1px solid ${ink(0.16)}`,
            borderRadius: 3,
            padding: '0 18px',
            cursor: 'pointer',
          }}
        >
          Reset
        </button>
      )}
      </div>
      {where !== undefined && where !== '' && (
        <a
          href={where}
          target="_blank"
          rel="noreferrer noopener"
          style={{
            font: `13px ${type.ui}`,
            color: ink(0.62),
            textDecorationColor: ink(0.2),
            textUnderlineOffset: 4,
            alignSelf: 'flex-start',
          }}
        >
          {new URL(where).host} &rarr;
        </a>
      )}
      {hint !== undefined && hint !== '' && (
        <span style={{ font: `13px/1.55 ${type.ui}`, color: ink(0.62) }}>{hint}</span>
      )}
      {shadowed !== undefined && shadowed.length > 0 && (
        <span style={{ font: `13px/1.55 ${type.ui}`, color: sev.attention }}>
          {shadowedNote(envName ?? label, shadowed, secret === true)}
        </span>
      )}
    </label>
  )
}

                                                          
  
                                                                          
                                                                               
                                                                             
                                                            
   
export function Status({ tone, children }: {
  tone: 'ok' | 'attention' | 'trouble'
  children: ReactNode
}) {
  return (
    <div
      style={{
        display: 'flex',
        gap: 12,
        alignItems: 'baseline',
        padding: '16px 18px',
        borderRadius: 3,
        background: `${sev[tone]}0D`,
        border: `1px solid ${sev[tone]}2E`,
      }}
    >
      <span
        aria-hidden
        style={{
          width: 7,
          height: 7,
          borderRadius: 99,
          background: sev[tone],
          flexShrink: 0,
          transform: 'translateY(-1px)',
        }}
      />
      <span style={{ font: `14px/1.6 ${type.ui}`, color: ink(0.8) }}>{children}</span>
    </div>
  )
}

                                                  
  
                                                                           
                                                                             
                                                                              
                                                                               
                                                               
  
                                                                              
                                  
   
function Mark({ severity }: { severity: 'ok' | 'warn' | 'fail' }) {
  const colour = { ok: sev.ok, warn: sev.attention, fail: sev.trouble }[severity]
  if (severity === 'warn') {
    return (
      <span
        aria-hidden
        style={{
          width: 7, height: 7, borderRadius: 99, marginTop: 7,
          background: colour, marginLeft: 3,
        }}
      />
    )
  }
  return (
    <svg
      aria-hidden
      viewBox="0 0 16 16"
      style={{ width: 13, height: 13, marginTop: 4, flexShrink: 0 }}
    >
      {severity === 'ok' ? (
        <path
          d="M2.5 8.6 L6.2 12.3 L13.5 4.2"
          fill="none"
          stroke={colour}
          strokeWidth="2.1"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ) : (
        <path
          d="M3.4 3.4 L12.6 12.6 M12.6 3.4 L3.4 12.6"
          fill="none"
          stroke={colour}
          strokeWidth="2.1"
          strokeLinecap="round"
        />
      )}
    </svg>
  )
}

                                                                 
  
                                                                           
                                                                            
                                                                              
                                                                            
                                                                           
                                                                  
  
                                                                             
                           
   
export function Rows({ rows }: {
  rows: { id: string, label: string, severity: 'ok' | 'warn' | 'fail', value: string, fix: string }[]
}) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
      {rows.map((row) => (
        <div
          key={row.id}
          style={{
            display: 'grid',
            gridTemplateColumns: '16px 1fr',
            gap: 13,
            alignItems: 'start',
                                                             
            padding: '10px 2px',
            borderTop: `1px solid ${ink(0.07)}`,
          }}
        >
          <Mark severity={row.severity} />
          <span style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            <span style={{ font: `600 13px ${type.ui}`, color: ink(0.88) }}>
              {row.label}
            </span>
            {                                                              
                                                                              
                                                                           
                                                        }
            {row.value !== '' && (
                                                                          
                                                                   
                                                                           
              <span style={{
                font: `13px/1.6 ${type.ui}`,
                color: ink(0.6),
                whiteSpace: 'pre-wrap',
              }}>
                {row.value}
              </span>
            )}
            {row.fix !== '' && (
              <span style={{
                font: `13px/1.6 ${type.ui}`,
                color: ink(0.44),
                whiteSpace: 'pre-wrap',
              }}>
                {row.fix}
              </span>
            )}
          </span>
        </div>
      ))}
    </div>
  )
}

                                                              
  
                                                                             
                                                                              
                                                                              
                                                       
  
                                                                             
                                                                             
                                                                            
                                                                      
                                                                             
                                          
   
                                                                       
  
                                                                              
                                                                             
                                                                            
                                                 
  
                                                                    
                                                                     
   
function useSteadySeconds(seconds: number): number {
  const anchor = useRef(Date.now() - seconds * 1000)
  const [now, setNow] = useState(() => Date.now())
  anchor.current = steadyAnchor(anchor.current, seconds, Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 250)
    return () => clearInterval(timer)
  }, [])
  return Math.max(0, (Math.max(now, anchor.current) - anchor.current) / 1000)
}

function NextCheck({ checks, every, limit }: { checks: number, every: number, limit: number }) {
  const [left, setLeft] = useState(every)
  useEffect(() => { setLeft(every) }, [checks, every])
  useEffect(() => {
    const timer = setInterval(() => setLeft((was) => Math.max(0, was - 1)), 1000)
    return () => clearInterval(timer)
  }, [])
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
      <span style={{ font: `13px ${type.machine}`, color: ink(0.62), fontVariantNumeric: 'tabular-nums' }}>
        {left > 0 ? `Next check in ${left}s` : 'Checking now'}
        {` · ${checks} check${checks === 1 ? '' : 's'} so far · waits up to ${Math.round(limit / 60)} min`}
      </span>
      <div style={{ height: 2, borderRadius: 1, background: ink(0.09), overflow: 'hidden' }}>
        <div style={{
          height: '100%',
          width: `${(left / every) * 100}%`,
          background: brass,
          transition: 'width 1000ms linear',
        }} />
      </div>
    </div>
  )
}

export function Ticker({ seconds }: { seconds: number }) {
                                                                        
                                                                              
                                                                 
  const whole = Math.floor(useSteadySeconds(seconds))
  const hours = Math.floor(whole / 3600)
  const pad = (one: number) => String(one).padStart(2, '0')
  const face = hours > 0
    ? `${hours}:${pad(Math.floor(whole / 60) % 60)}:${pad(whole % 60)}`
    : `${pad(Math.floor(whole / 60))}:${pad(whole % 60)}`

  return (
    <div
      aria-hidden
      style={{
        position: 'fixed',
        inset: 0,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        pointerEvents: 'none',
        zIndex: 0,
        overflow: 'hidden',
      }}
    >
      <span style={{
        font: `500 min(34vw, 46vh) ${type.machine}`,
        lineHeight: 1,
        color: 'rgba(255, 255, 255, 0.04)',
        fontVariantNumeric: 'tabular-nums',
        letterSpacing: '-.02em',
        userSelect: 'none',
      }}>{face}</span>
    </div>
  )
}

export function Installing({ step, done, total, seconds, budget, note, detail, history, onStop }: {
  step: string
  done: number
  total: number
  seconds: number
                                                                              
  budget?: number
                                                      
  detail?: Record<string, number | string>
                                                                                 
  history?: string[]
  note: string
  onStop?: () => void
}) {
                                                                              
                                                                            
                                                                               
                                                                              
  const marks = Math.max(total, 1)
  const gbDone = Number(detail?.gb_done ?? NaN)
  const gbTotal = Number(detail?.gb_total ?? NaN)
  const mbps = Number(detail?.mbps ?? NaN)
  const links = Number(detail?.connections ?? NaN)
  const plotting = Number.isFinite(gbDone) && Number.isFinite(gbTotal) && gbTotal > 0
  const within = plotting ? Math.min(gbDone / gbTotal, 1) : 0

                                                                              
                                                                              
                                                                  
  const [trace, setTrace] = useState<number[]>([])
  useEffect(() => {
    if (!plotting) { setTrace((was) => (was.length === 0 ? was : [])); return }
    if (!Number.isFinite(mbps)) return
    setTrace((was) => (was.length > 240 ? [...was.slice(-239), mbps] : [...was, mbps]))
  }, [plotting, mbps, gbDone])

  const steady = useSteadySeconds(seconds)
  const minutes = Math.floor(steady / 60)
  const elapsed = minutes >= 1
    ? `${minutes}m ${String(Math.floor(steady % 60)).padStart(2, '0')}s`
    : `${Math.floor(steady)}s`
  const expect = String(detail?.expect ?? '')
  const checks = Number(detail?.checks ?? NaN)
  const checkEvery = Number(detail?.check_every ?? NaN)
  const waitsUpTo = Number(detail?.waits_up_to ?? NaN)
                                                                           
                                                                          
                                                                
  const allowed = budget !== undefined && budget >= 120
    ? `waits up to ${Math.round(budget / 60)} min`
    : ''
  const seen = (history ?? []).filter((one) => one !== step).slice(-3)

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 18, position: 'relative', zIndex: 1 }}>
      <style>{`
        @keyframes onboard-here {
          0%, 100% { opacity: .95; }
          50%      { opacity: .3; }
        }
        .onboard-here { animation: onboard-here 1600ms ease-in-out infinite; }
        @media (prefers-reduced-motion: reduce) {
          .onboard-here { animation: none; opacity: .6; }
        }
      `}</style>
      <div
        role="progressbar"
        aria-valuenow={done}
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuetext={step}
        style={{ display: 'grid', gridTemplateColumns: `repeat(${marks}, 1fr)`, gap: 3 }}
      >
        {Array.from({ length: marks }, (_, index) => {
          const passed = index < done
          const here = index === done
          return (
            <span key={index} style={{
              height: 6,
              borderRadius: 2,
              background: passed ? brass : ink(0.09),
              position: 'relative',
              overflow: 'hidden',
            }}>
              {here && (
                <span className="onboard-here" style={{
                  position: 'absolute',
                  inset: 0,
                                                                               
                                                                            
                                                                               
                                                
                  width: plotting ? `${Math.max(within * 100, 4)}%` : '100%',
                  background: brass,
                  transition: `width 600ms ${ease}`,
                }} />
              )}
            </span>
          )
        })}
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
        <span style={{ font: `16px/1.55 ${type.ui}`, color: ink(0.92) }}>{step}</span>
        <span style={{
          font: `13px ${type.machine}`,
          color: ink(0.62),
          fontVariantNumeric: 'tabular-nums',
        }}>
          {total > 0 ? `step ${Math.min(done + 1, total)} of ${total} · ` : ''}{elapsed}
          {allowed !== '' ? ` · ${allowed}` : ''}
        </span>
        {expect !== '' && (
          <span style={{ font: `13px/1.55 ${type.ui}`, color: ink(0.5), maxWidth: '58ch' }}>{expect}</span>
        )}
      </div>
      {Number.isFinite(checks) && Number.isFinite(checkEvery) && Number.isFinite(waitsUpTo) && checkEvery > 0 && (
        <NextCheck checks={checks} every={checkEvery} limit={waitsUpTo} />
      )}

      {plotting && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <div style={{
            display: 'flex', gap: 26, flexWrap: 'wrap',
            font: `13px ${type.machine}`, color: ink(0.62),
            fontVariantNumeric: 'tabular-nums',
          }}>
            <span><b style={{ color: ink(0.9), fontWeight: 500 }}>{gbDone.toFixed(2)}</b> of {gbTotal.toFixed(2)} GB</span>
            {Number.isFinite(mbps) && (
              <span><b style={{ color: ink(0.9), fontWeight: 500 }}>{Math.round(mbps)}</b> MB/s</span>
            )}
            {Number.isFinite(links) && (
              <span><b style={{ color: ink(0.9), fontWeight: 500 }}>{links}</b> connection{links === 1 ? '' : 's'}</span>
            )}
          </div>
          <Sparkline values={trace} />
        </div>
      )}

      {seen.length > 0 && (
                                                                              
                                                                             
                                                                              
        <div style={{
          display: 'flex', flexDirection: 'column', gap: 4,
          maxHeight: 66, overflow: 'hidden',
          borderTop: `1px solid ${ink(0.07)}`, paddingTop: 12,
        }} aria-hidden>
          {seen.map((one, index) => (
            <span key={`${one}-${index}`} style={{
              font: `13px/1.55 ${type.ui}`,
              color: ink(0.34 - (seen.length - 1 - index) * 0.09),
              whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis',
            }}>{one}</span>
          ))}
        </div>
      )}

      {note !== '' && (
        <span style={{ font: `13px/1.65 ${type.ui}`, color: ink(0.5), maxWidth: '58ch' }}>
          {note}
        </span>
      )}

      {onStop !== undefined && (
        <button type="button" onClick={onStop} style={{
          alignSelf: 'flex-start',
          font: `600 11px ${type.machine}`,
          letterSpacing: '.14em',
          textTransform: 'uppercase',
          color: ink(0.55),
          background: 'transparent',
          border: `1px solid ${ink(0.16)}`,
          borderRadius: 3,
          padding: '9px 14px',
          cursor: 'pointer',
        }}>
          Stop and tear it down
        </button>
      )}
    </div>
  )
}


                                                                     
  
                                                                           
                                                                        
                                                                              
                                       
   
function Sparkline({ values }: { values: number[] }) {
  const width = 640
  const height = 58
  if (values.length < 2) {
    return <div style={{ height, borderRadius: 3, background: ink(0.04) }} />
  }
  const top = Math.max(...values, 1)
  const step = width / (values.length - 1)
  const y = (one: number) => height - 2 - (one / top) * (height - 6)
  const line = values.map((one, index) => `${index === 0 ? 'M' : 'L'} ${(index * step).toFixed(1)} ${y(one).toFixed(1)}`).join(' ')
  const last = values[values.length - 1] ?? 0
  return (
    <svg viewBox={`0 0 ${width} ${height}`} role="img"
      aria-label={`Transfer rate, now ${Math.round(last)} megabytes per second`}
      style={{ width: '100%', height, display: 'block' }}>
      <path d={`${line} L ${width} ${height} L 0 ${height} Z`} fill={brass} opacity={0.09} />
      <path d={line} fill="none" stroke={brass} strokeWidth={1.6} strokeLinejoin="round" />
      <circle cx={width} cy={y(last)} r={2.6} fill={brass} />
    </svg>
  )
}


                                                     
  
                                                                           
                                                                           
                                                                               
                                                                               
                                                                             
                            
   
export function Waiting({ says, since }: { says: string, since: number }) {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    setSeconds(0)
    const timer = setInterval(() => setSeconds((was) => was + 1), 1000)
    return () => clearInterval(timer)
  }, [since])

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <style>{`
        @keyframes onboard-sweep {
          0%   { transform: translateX(-110%); }
          100% { transform: translateX(420%); }
        }
        @media (prefers-reduced-motion: reduce) {
          .onboard-sweep { animation: none !important; width: 55% !important; }
        }
      `}</style>
      <div
        aria-hidden
        style={{
          height: 2,
          background: ink(0.09),
          borderRadius: 99,
          overflow: 'hidden',
        }}
      >
        <div
          className="onboard-sweep"
          style={{
            height: '100%',
            width: '24%',
            background: brass,
            animation: `onboard-sweep 1300ms ${ease} infinite`,
          }}
        />
      </div>
      <div
        style={{
          font: `13px ${type.machine}`,
          color: ink(0.62),
          fontVariantNumeric: 'tabular-nums',
        }}
      >
        {says}{seconds >= 3 ? ` · ${seconds}s` : ''}
      </div>
    </div>
  )
}

                                                                            
                 
  
                                                                             
                                                                               
                                                                            
                                                                             
                                                                    
  
                                                                        
                                                                               
                                  
   
                                                                              
                                                            
