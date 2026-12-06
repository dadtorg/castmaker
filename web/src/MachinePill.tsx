import { Component, useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { ApiError, api } from './api.ts'
import { locale, t } from './catalog/i18n.ts'
import { AMBER, CREAM, cream, mono, systemPill } from './catalog/ui.ts'
import { shapeOf, trace } from './trace.ts'
import { BUG_GAP } from './BugReport.tsx'

export const MACHINE_CHANGED = 'castmaker:machine-changed'

const LOOK_BUSY_MS = 4000
const LOOK_QUIET_MS = 20000
const LABEL_MS = 8000
const IDLE_MINUTES = 15
const LEASE_SECONDS = IDLE_MINUTES * 60
export const WIDE = 'min(340px, calc(100vw - 28px))'
const STOP_RED = '#DF7F73'

export type MachineWord = 'off' | 'starting' | 'ready' | 'rendering' | 'stopping' | 'trouble'

export type PillScreen = 'setup' | 'studio'

export interface MachineFrame {
  file: string
  place: string
  name: string
  href: string
}

export interface MachineState {
  state: MachineWord
  said: string
  step: number
  steps: number
  step_name?: string
  began_at?: number | null
  last_start_seconds?: number | null
  files_done?: number | null
  files_total?: number | null
  last_finished_at?: string
  gpu: string
  hourly: number
  spent: number | null
  idle_stop_at: number | null
  stop_for_good_at: number | null
  keep_soon: boolean
  can_start: boolean
  open_setup: boolean
  can_stop: boolean
  setup_running: boolean
  disk: { size_gb: number | null, monthly_usd: number | null } | null
  foreign: { id: string, name: string, hourly?: number | null }[]
  writing: number
  rendering: number
  waiting: number
  per_minute: number
  images?: number
  per_image?: number | null
  frames?: MachineFrame[]
  last_run?: { images: number, spent: number } | null
  quote?: { gpu: string, hourly?: number | null } | null
  set_up_missing?: string[]
}

const clock = (seconds: number): string =>
  new Date(seconds * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

const elapsed = (seconds: number): string => {
  const whole = Math.max(0, Math.floor(seconds))
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}
const running = (seen: MachineState | null): boolean => seen !== null && (seen.state === 'ready' || seen.state === 'rendering')
const perHour = (seen: MachineState): number => Math.round(seen.per_minute * 60)

const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value)

export function price(usd: unknown): string {
  return finite(usd) ? usd.toFixed(2) : '—'
}

export function money(usd: unknown): string {
  if (!finite(usd)) return '—'
  if (usd < 0.995) {
    const cents = Math.max(0, usd) * 100
    return t('machine.cents', { n: cents < 10 ? String(Math.round(cents * 10) / 10) : String(Math.round(cents)) })
  }
  return t('machine.dollars', { n: usd.toFixed(2) })
}

function stateWord(seen: MachineState): string {
  switch (seen.state) {
    case 'starting': return seen.steps > 0
      ? t('machine.pill_starting_step', { step: seen.step, steps: seen.steps })
      : t('machine.pill_starting')
    case 'ready': return t('machine.pill_ready')
    case 'rendering': return t('machine.pill_rendering')
    case 'stopping': return t('machine.pill_stopping')
    case 'trouble': return t('machine.pill_trouble')
    default: return t('machine.pill_off')
  }
}

export function pillWords(seen: MachineState | null, now = Date.now() / 1000): string[] {
  if (seen === null) return [t('machine.pill_unknown')]
  const words = [stateWord(seen)]
  if (seen.state === 'starting') {
    if (seen.began_at != null) words.push(elapsed(now - seen.began_at))
    if (seen.spent != null) words.push(money(seen.spent))
  } else if (seen.state === 'rendering') {
    if (seen.per_image != null) words.push(t('machine.tile_per_image', { money: money(seen.per_image) }))
    else if (seen.spent != null) words.push(t('machine.tile_spent', { money: money(seen.spent) }))
    if (seen.per_minute > 0) words.push(t('machine.tile_per_hour', { n: perHour(seen) }))
  } else if (seen.state === 'ready' && seen.idle_stop_at != null) {
    words.push(t('machine.tile_stops_in', { time: elapsed(seen.idle_stop_at - now) }))
  }
  return words
}

export function startsItself(seen: MachineState | null, screen: PillScreen, arrived: boolean, startedFor: number): boolean {
  if (seen === null || screen !== 'studio' || !seen.can_start) return false
  return arrived || seen.waiting > startedFor
}

const RADIUS = 9
const AROUND = 2 * Math.PI * RADIUS

function Arc({ from, length, colour, width, pulse = false }: { from: number, length: number, colour: string, width: number, pulse?: boolean }) {
  return (
    <circle cx="11" cy="11" r={RADIUS} fill="none" stroke={colour} strokeWidth={width}
      strokeDasharray={`${Math.max(0, length)} ${AROUND}`} strokeDashoffset={-from} transform="rotate(-90 11 11)"
      style={pulse ? { animation: 'catPulse 1.4s infinite' } : undefined} />
  )
}

export function Ring({ seen, now }: { seen: MachineState | null, now: number }) {
  const word = seen?.state
  const count = seen !== null && seen.steps > 0 ? seen.steps : 6
  const segment = AROUND / count
  let marks = <Arc from={0} length={AROUND} colour={cream(0.4)} width={1} />
  if (seen !== null && word === 'starting') {
    const done = Math.max(0, seen.step - 1)
    marks = <>{Array.from({ length: count }, (_unused, index) => (
      <Arc key={index} from={index * segment + 1.2} length={segment - 2.4} width={3}
        colour={index <= done ? CREAM : cream(0.22)} pulse={index === done} />
    ))}</>
  } else if (word === 'rendering') {
    marks = <>
      <Arc from={0} length={AROUND} colour={AMBER} width={3} />
      <circle cx="11" cy="11" r="3.5" fill={AMBER} style={{ animation: 'catPulse 1.4s infinite' }} />
    </>
  } else if (seen !== null && word === 'ready') {
    const left = seen.idle_stop_at == null ? 1 : Math.min(1, Math.max(0, (seen.idle_stop_at - now) / LEASE_SECONDS))
    marks = <>
      <Arc from={0} length={AROUND} colour={cream(0.22)} width={1} />
      <Arc from={0} length={AROUND * left} colour={AMBER} width={3} />
    </>
  } else if (word === 'stopping') {
    marks = <circle cx="11" cy="11" r={RADIUS} fill="none" stroke={CREAM} strokeWidth={1.5} strokeDasharray="2 3" />
  } else if (word === 'trouble') {
    marks = <>
      <Arc from={0} length={AROUND} colour={AMBER} width={1.5} />
      <text x="11" y="15" textAnchor="middle" fill={AMBER} style={{ font: `700 11px ${mono}` }}>!</text>
    </>
  }
  return <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true" style={{ flex: 'none' }}>{marks}</svg>
}

const LINE = { font: `10.5px/1.6 ${mono}`, color: cream(0.62), fontVariantNumeric: 'tabular-nums' } as const
const WORD = { font: `10.5px ${mono}`, color: cream(0.62) } as const
const MID = { font: `600 14px/1.2 ${mono}`, color: CREAM, fontVariantNumeric: 'tabular-nums' } as const
const BIG = { font: `600 30px/1 ${mono}`, color: CREAM, fontVariantNumeric: 'tabular-nums' } as const
const SMALL_LINK = { font: `9.5px ${mono}`, letterSpacing: '.1em', color: cream(0.55), background: 'none', border: 'none', padding: 0, cursor: 'pointer', textDecoration: 'none' } as const
const ACTION = (colour: string, off: boolean) => ({
  font: `600 8.5px ${mono}`, letterSpacing: '.14em', color: off ? cream(0.35) : colour, background: 'transparent',
  border: `1px solid ${off ? cream(0.14) : colour}`, borderRadius: 99, padding: '7px 0', cursor: off ? 'default' : 'pointer', width: '100%',
})

function Figures({ items }: { items: [string, string][] }) {
  return (
    <div className="machine-figures" style={{ display: 'grid', gridTemplateColumns: `repeat(${items.length}, auto)`, justifyContent: 'space-between', gap: 10 }}>
      {items.map(([figure, word]) => (
        <div key={word} style={{ whiteSpace: 'nowrap' }}>
          <span style={MID}>{figure}</span> <span style={WORD}>{word}</span>
        </div>
      ))}
    </div>
  )
}

function Blocks({ step, steps }: { step: number, steps: number }) {
  return (
    <div aria-hidden="true" style={{ display: 'flex', gap: 4 }}>
      {Array.from({ length: steps }, (_unused, index) => (
        <span key={index} className="machine-block" style={{
          flex: 1, height: 8, borderRadius: 2, boxSizing: 'border-box',
          border: `1.5px solid ${index < step ? CREAM : cream(0.3)}`,
          background: index < step - 1 ? CREAM : 'transparent',
          animation: index === step - 1 ? 'catPulse 1.4s infinite' : 'none',
        }} />
      ))}
    </div>
  )
}

export function StartProgress({ seen, now }: { seen: MachineState, now: number }) {
  const began = seen.began_at ?? null
  const last = seen.last_start_seconds ?? null
  const total = seen.files_total ?? null
  const done = Math.min(seen.files_done ?? 0, total ?? 0)
  return (
    <div className="machine-start" style={{ display: 'flex', flexDirection: 'column', gap: 9 }}>
      {(began !== null || last !== null) && (
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 12 }}>
          {began !== null && <span style={{ ...BIG, animation: 'catPulse 2.8s infinite' }}>{elapsed(now - began)}</span>}
          {last !== null && <span style={WORD}>{t('machine.last_start', { n: Math.max(1, Math.round(last / 60)) })}</span>}
        </div>
      )}
      {seen.steps > 0 && <Blocks step={seen.step} steps={seen.steps} />}
      {(seen.step_name ?? '') !== '' && <div style={{ ...LINE, color: CREAM }}>{seen.step_name}</div>}
      {seen.steps > 0 && seen.step === seen.steps && seen.said !== '' && <div style={LINE}>{seen.said}</div>}
      {total !== null && total > 0 && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <div aria-hidden="true" style={{ display: 'flex', flexWrap: 'wrap', gap: 3 }}>
            {Array.from({ length: total }, (_unused, index) => (
              <span key={index} className="machine-file" style={{
                width: 9, height: 9, borderRadius: 2, boxSizing: 'border-box',
                border: `1.5px solid ${index < done ? CREAM : cream(0.35)}`,
                background: index < done ? CREAM : 'transparent',
                animation: index === done ? 'catPulse 1.4s infinite' : 'none',
              }} />
            ))}
          </div>
          <span style={{ ...WORD, fontVariantNumeric: 'tabular-nums' }}>{done}/{total}</span>
        </div>
      )}
    </div>
  )
}

function Advice({ seen }: { seen: MachineState }) {
  return (
    <div className="machine-advice" style={{ ...LINE, display: 'flex', flexDirection: 'column', gap: 2, borderLeft: `2px solid ${cream(0.3)}`, paddingLeft: 9 }}>
      <span>{t('machine.advice_queue')}</span>
      <span>{t('machine.advice_average')}</span>
      {seen.stop_for_good_at !== null && <span>{t('machine.advice_never_past', { time: clock(seen.stop_for_good_at) })}</span>}
    </div>
  )
}

export function MachinePanel({ seen, screen, busy, note, asking, reportWord, onStart, onStop, onConfirmStop, onCancelStop, onKeep, onSetup, onCopy, now = Date.now() / 1000 }: {
  seen: MachineState | null
  screen: PillScreen
  busy: string
  note: string
  asking: boolean
  reportWord: string
  onStart: () => void
  onStop: () => void
  onConfirmStop: () => void
  onCancelStop: () => void
  onKeep: () => void
  onSetup: () => void
  onCopy: () => void
  now?: number
}) {
  const [advising, setAdvising] = useState(false)
  const word = seen?.state
  const perImage = seen?.per_image ?? null
  const summary = (images: number, spent: number): [string, string][] => [
    [String(images), t('machine.images_word')],
    [money(spent), t('machine.spent_word')],
    [perImage === null ? '—' : money(perImage), t('machine.per_image_word')],
  ]
  const stopButton = seen !== null && seen.can_stop && !asking && (
    <button type="button" disabled={busy !== ''} onClick={onStop} style={ACTION(STOP_RED, busy !== '')}>
      {busy === 'stop' ? t('machine.stopping') : t('machine.stop')}
    </button>
  )
  return (
    <div className="machine-panel" role="dialog" aria-label={t('machine.title')} style={{
      position: 'fixed', right: 14, bottom: 58, zIndex: 45, width: WIDE, boxSizing: 'border-box',
      background: 'rgba(29,25,22,.97)', border: `1px solid ${cream(0.14)}`, borderRadius: 10,
      boxShadow: '0 18px 44px rgba(0,0,0,.5)', padding: '14px 16px 12px', display: 'flex', flexDirection: 'column', gap: 12,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, font: `600 9px ${mono}`, letterSpacing: '.18em', color: word === 'trouble' ? AMBER : CREAM }}>
          <Ring seen={seen} now={now} />
          {seen === null ? t('machine.pill_unknown') : stateWord(seen)}
        </div>
        {seen !== null && word !== 'trouble' && word !== 'stopping' && (
          <button type="button" aria-expanded={advising} aria-label={t('machine.advice_hint')} onClick={() => setAdvising((was) => !was)}
            style={{ ...SMALL_LINK, width: 20, height: 20, borderRadius: 99, border: `1px solid ${cream(0.35)}`, color: CREAM }}>?</button>
        )}
      </div>
      {advising && seen !== null && <Advice seen={seen} />}
      {seen !== null && seen.said !== '' && word !== 'starting' && (
        <div style={{ ...LINE, color: word === 'trouble' ? AMBER : cream(0.62) }}>{seen.said}</div>
      )}
      {seen !== null && word === 'starting' && <StartProgress seen={seen} now={now} />}
      {seen !== null && word === 'rendering' && (
        <>
          <div>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 9 }}>
              <span style={BIG}>{money(perImage ?? seen.spent ?? 0)}</span>
              <span style={WORD}>{perImage !== null ? t('machine.per_image_avg') : t('machine.spent_word')}</span>
            </div>
            {seen.per_minute > 0 && <div style={{ ...MID, marginTop: 7 }}>{t('machine.per_hour', { n: perHour(seen) })}</div>}
          </div>
          <Figures items={[
            [String(seen.images ?? 0), t('machine.done')],
            [String(seen.waiting + seen.rendering), t('machine.waiting_word')],
            [money(seen.spent ?? 0), t('machine.spent_word')],
          ]} />
        </>
      )}
      {seen !== null && word === 'ready' && (
        <>
          {seen.idle_stop_at !== null && (
            <div>
              <div style={WORD}>{t('machine.stops_in')}</div>
              <div style={{ ...BIG, fontSize: 34, color: AMBER, marginTop: 4 }}>{elapsed(seen.idle_stop_at - now)}</div>
            </div>
          )}
          <Figures items={summary(seen.images ?? 0, seen.spent ?? 0)} />
        </>
      )}
      {seen !== null && word === 'off' && seen.last_run != null && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={WORD}>{t('machine.last_run')}</div>
          <Figures items={summary(seen.last_run.images, seen.last_run.spent)} />
        </div>
      )}
      {seen !== null && seen.gpu !== '' && (word === 'starting' || word === 'rendering') && (
        <div style={LINE}>
          <div>{t('machine.price', { gpu: seen.gpu, price: price(seen.hourly) })}</div>
          {word === 'rendering' && <div>{t('machine.stops_after', { n: IDLE_MINUTES })}</div>}
        </div>
      )}
      {seen !== null && screen === 'studio' && seen.can_start && seen.quote != null && (
        <div style={LINE}>
          {seen.quote.gpu === ''
            ? t('machine.no_stock')
            : finite(seen.quote.hourly) ? t('machine.price', { gpu: seen.quote.gpu, price: price(seen.quote.hourly) }) : seen.quote.gpu}
        </div>
      )}
      {seen !== null && seen.disk !== null && word === 'off' && (
        <div style={LINE}>
          {finite(seen.disk.size_gb) && finite(seen.disk.monthly_usd)
            ? t('machine.disk', { gb: seen.disk.size_gb, n: price(seen.disk.monthly_usd) })
            : t('machine.disk_new')}
          {' · '}
          <a href="https://console.runpod.io/user/storage" target="_blank" rel="noreferrer noopener" style={{ color: cream(0.5) }}>
            {t('machine.manage_disk')}
          </a>
        </div>
      )}
      {seen?.foreign.map((one) => (
        <div key={one.id} style={{ ...LINE, color: AMBER }}>
          {finite(one.hourly) ? t('machine.foreign', { name: one.name, n: price(one.hourly) }) : t('machine.foreign_unpriced', { name: one.name })}
        </div>
      ))}
      {note !== '' && <div style={{ ...LINE, color: AMBER }}>{note}</div>}
      {seen !== null && screen === 'studio' && seen.can_start && (
        <button type="button" disabled={busy !== ''} onClick={onStart} style={ACTION(AMBER, busy !== '')}>
          {busy === 'start' ? t('machine.starting') : t('machine.start')}
        </button>
      )}
      {seen !== null && screen === 'studio' && seen.open_setup && (seen.set_up_missing ?? []).map((gap) => (
        <div key={gap} style={{ ...LINE, color: AMBER }}>{gap}</div>
      ))}
      {seen !== null && screen === 'studio' && (seen.open_setup || note !== '') && (
        <button type="button" onClick={onSetup} style={ACTION(CREAM, false)}>{t('machine.open_setup')}</button>
      )}
      {word === 'ready' && seen !== null && seen.can_stop && !asking ? (
        <div style={{ display: 'flex', gap: 8 }}>
          <button type="button" disabled={busy !== ''} onClick={onKeep} style={ACTION(AMBER, busy !== '')}>{t('machine.keep')}</button>
          {stopButton}
        </div>
      ) : stopButton}
      {asking && (
        <>
          <div style={{ ...LINE, color: STOP_RED }}>{t('machine.stop_setup_warn')}</div>
          <button type="button" onClick={onConfirmStop} style={ACTION(STOP_RED, false)}>{t('machine.stop_setup')}</button>
          <button type="button" onClick={onCancelStop} style={ACTION(AMBER, false)}>{t('machine.keep_going')}</button>
        </>
      )}
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, borderTop: `1px solid ${cream(0.1)}`, paddingTop: 9 }}>
        <button type="button" onClick={onCopy} style={SMALL_LINK}>{reportWord}</button>
        <a href="/docs/user-guide/" target="_blank" rel="noopener noreferrer" aria-label={t('machine.help_hint')} style={SMALL_LINK}>{t('machine.help')}</a>
      </div>
    </div>
  )
}

export function FrameStrip({ frames, label }: { frames: MachineFrame[], label: string }) {
  return (
    <div className="machine-frames" style={{
      position: 'fixed', right: `calc(${WIDE} + ${22 + BUG_GAP}px)`, bottom: 14, zIndex: 30,
      display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 6,
    }}>
      {label !== '' && (
        <div style={{ font: `10px ${mono}`, color: CREAM, background: 'rgba(29,25,22,.9)', border: `1px solid ${cream(0.14)}`, borderRadius: 6, padding: '3px 8px', whiteSpace: 'nowrap' }}>
          {label}
        </div>
      )}
      <div style={{ display: 'flex', flexDirection: 'row-reverse', gap: 6 }}>
        {frames.map((frame, index) => (
          <a key={frame.file} className={`machine-frame machine-frame-${index}`} href={frame.href} aria-label={[frame.place, frame.name].filter(Boolean).join(' · ')}>
            <img src={frame.file} alt="" width={60} height={60} loading="lazy" style={{
              display: 'block', width: 60, height: 60, objectFit: 'cover', borderRadius: 6, boxSizing: 'border-box',
              border: index === 0 ? `2px solid ${CREAM}` : `1px solid ${cream(0.18)}`,
            }} onError={(event) => { (event.currentTarget.parentElement as HTMLElement).style.display = 'none' }} />
          </a>
        ))}
      </div>
    </div>
  )
}

function LiveMachinePill({ onSetup, screen, arrived, onArrived }: PillProps) {
  const [seen, setSeen] = useState<MachineState | null>(null)
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState('')
  const [note, setNote] = useState('')
  const [asking, setAsking] = useState(false)
  const [report, setReport] = useState(t('machine.copy_report'))
  const openRef = useRef(open)
  openRef.current = open
  const startedFor = useRef(0)
  const autoBusy = useRef(false)
  const newest = useRef<string | null>(null)
  const [label, setLabel] = useState('')
  const [now, setNow] = useState(() => Date.now() / 1000)

  const look = useCallback(async (fresh = false): Promise<void> => {
    try {
      const query = [fresh ? 'fresh=1' : '', openRef.current ? 'quote=1' : '', `locale=${encodeURIComponent(locale())}`].filter(Boolean).join('&')
      const answer = await api.get<MachineState>(`/api/setup/machine?${query}`)
      setSeen(answer)
    } catch (cause) {
      trace('machine_poll_failed', shapeOf(cause))
    }
  }, [])

  useEffect(() => {
    const first = seen?.frames?.[0]
    if (seen === null) return
    const file = first?.file ?? ''
    if (newest.current === null || first === undefined || file === newest.current) {
      newest.current = file
      return
    }
    newest.current = file
    setLabel([first.place, first.name].filter(Boolean).join(' · '))
  }, [seen])
  useEffect(() => {
    if (label === '') return
    const id = window.setTimeout(() => setLabel(''), LABEL_MS)
    return () => window.clearTimeout(id)
  }, [label])
  useEffect(() => {
    if (seen?.state !== 'starting' && seen?.state !== 'ready') return
    const id = window.setInterval(() => setNow(Date.now() / 1000), 1000)
    return () => window.clearInterval(id)
  }, [seen?.state])
  const quiet = seen === null || (['off', 'ready', 'trouble'].includes(seen.state) && seen.waiting === 0 && seen.writing === 0)
  useEffect(() => {
    let alive = true
    let timer: ReturnType<typeof setTimeout> | undefined
    const next = (): void => {
      timer = setTimeout(() => {
        void (document.visibilityState === 'visible' ? look() : Promise.resolve()).finally(() => { if (alive) next() })
      }, quiet && !open ? LOOK_QUIET_MS : LOOK_BUSY_MS)
    }
    void look().finally(() => { if (alive) next() })
    return () => { alive = false; if (timer !== undefined) clearTimeout(timer) }
  }, [look, quiet, open, screen])

  useEffect(() => {
    if (!open) return
    const closeOnEscape = (event: KeyboardEvent): void => { if (event.key === 'Escape') setOpen(false) }
    const closeOutside = (event: PointerEvent): void => {
      const inside = (event.target as Element | null)?.closest?.('.machine-panel, .machine-pill')
      if (inside === null || inside === undefined) setOpen(false)
    }
    window.addEventListener('keydown', closeOnEscape)
    window.addEventListener('pointerdown', closeOutside)
    return () => {
      window.removeEventListener('keydown', closeOnEscape)
      window.removeEventListener('pointerdown', closeOutside)
    }
  }, [open])

  const act = async (word: string, work: () => Promise<unknown>, fallback: string): Promise<boolean> => {
    setBusy(word)
    setNote('')
    let done = true
    try {
      await work()
    } catch (cause) {
      done = false
      setNote(cause instanceof ApiError && cause.said !== '' ? cause.said : fallback)
    }
    await look(true)
    window.dispatchEvent(new Event(MACHINE_CHANGED))
    setBusy('')
    return done
  }

  const start = (): Promise<boolean> =>
    act('start', () => api.post('/api/setup/tasks', { kind: 'set_up_renderer', confirm: 'set_up_renderer' }), t('machine.start_failed'))

  useEffect(() => {
    if (seen === null) return
    if (seen.waiting === 0) startedFor.current = 0
    const arrivedNow = arrived && screen === 'studio'
    if (arrivedNow) onArrived()
    if (autoBusy.current || busy !== '' || !startsItself(seen, screen, arrivedNow, startedFor.current)) return
    startedFor.current = seen.waiting
    autoBusy.current = true
    void start().then((done) => {
      autoBusy.current = false
      if (!done) setOpen(true)
    })
  }, [seen, screen, arrived])

  const stop = (): void => {
    setAsking(false)
    void act('stop', () => api.post('/api/setup/pod/stop', { confirm: 'stop_pod' }), t('machine.stop_failed'))
  }

  const copy = async (): Promise<void> => {
    setReport(t('machine.copying'))
    try {
      const response = await fetch('/api/setup/report')
      if (!response.ok) throw new Error(String(response.status))
      const answer = await response.json() as { text: string }
      await navigator.clipboard.writeText(answer.text)
      setReport(t('machine.copied'))
    } catch {
      setReport(t('machine.copy_failed'))
    }
    window.setTimeout(() => setReport(t('machine.copy_report')), 4000)
  }

  const frames = screen === 'studio' && running(seen) ? (seen?.frames ?? []) : []
  const lit = seen !== null && seen.state !== 'off'
  return (
    <>
      {frames.length > 0 && <FrameStrip frames={frames} label={label} />}
      <button type="button" className="machine-pill" aria-expanded={open} aria-label={t('machine.title')}
        onClick={() => setOpen((was) => !was)}
        style={{
          ...systemPill, position: 'fixed', right: 14, bottom: 14, zIndex: 30, width: WIDE, boxSizing: 'border-box',
          padding: '6px 13px 6px 7px', gap: 9, font: `9.5px ${mono}`, letterSpacing: '.12em',
          color: seen?.state === 'trouble' ? AMBER : lit ? CREAM : cream(0.62), whiteSpace: 'nowrap', overflow: 'hidden',
        }}>
        <Ring seen={seen} now={now} />
        {pillWords(seen, now).map((word, index) => (
          <span key={`${index}-${word}`} className={index === 0 ? undefined : 'machine-pill-detail'}
            style={{ fontVariantNumeric: 'tabular-nums' }}>{index === 0 ? word : `· ${word}`}</span>
        ))}
      </button>
      {open && (
        <MachinePanel
          seen={seen}
          screen={screen}
          busy={busy}
          note={note}
          asking={asking}
          reportWord={report}
          onStart={() => void start()}
          onStop={() => { if (seen?.setup_running) setAsking(true); else stop() }}
          onConfirmStop={stop}
          onCancelStop={() => setAsking(false)}
          onKeep={() => void act('keep', () => api.post('/api/setup/pod/lease', {}), t('machine.keep_failed'))}
          onSetup={() => { setOpen(false); onSetup() }}
          onCopy={() => void copy()}
          now={now}
        />
      )}
    </>
  )
}

interface PillProps {
  onSetup: () => void
  screen: PillScreen
  arrived: boolean
  onArrived: () => void
}

export function PillFallback() {
  return (
    <button type="button" className="machine-pill" onClick={() => window.location.reload()}
      style={{ ...systemPill, position: 'fixed', right: 14, bottom: 14, zIndex: 30, color: AMBER }}>
      {t('machine.unavailable')} · {t('machine.reload')}
    </button>
  )
}

export class PillBoundary extends Component<{ children: ReactNode }, { broken: boolean }> {
  override state = { broken: false }

  static getDerivedStateFromError(): { broken: boolean } {
    return { broken: true }
  }

  override componentDidCatch(error: unknown): void {
    trace('machine_pill_crashed', shapeOf(error))
  }

  override render() {
    return this.state.broken ? <PillFallback /> : this.props.children
  }
}

export function MachinePill(props: PillProps) {
  return <PillBoundary><LiveMachinePill {...props} /></PillBoundary>
}
