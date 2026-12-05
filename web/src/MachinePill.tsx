import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, api } from './api.ts'
import { t } from './catalog/i18n.ts'
import { AMBER, CREAM, cream, mono, systemPill } from './catalog/ui.ts'
import { shapeOf, trace } from './trace.ts'

export const MACHINE_CHANGED = 'castmaker:machine-changed'

const LOOK_BUSY_MS = 4000
const LOOK_QUIET_MS = 20000
const CELEBRATE_MS = 90000
const GREEN = '#8FBF8F'

export type MachineWord = 'off' | 'starting' | 'ready' | 'rendering' | 'stopping' | 'trouble'

export type PillScreen = 'setup' | 'studio'

export interface MachineState {
  state: MachineWord
  said: string
  step: number
  steps: number
  step_name?: string
  began_at?: number | null
  estimate_seconds?: number | null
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
  foreign: { id: string, name: string, hourly: number }[]
  writing: number
  rendering: number
  waiting: number
  per_minute: number
  quote?: { gpu: string, hourly: number } | null
  set_up_missing?: string[]
}

const clock = (seconds: number): string =>
  new Date(seconds * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

const rate = (perMinute: number): string => String(Math.round(perMinute * 10) / 10)
const elapsed = (seconds: number): string => {
  const whole = Math.max(0, Math.floor(seconds))
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}
const running = (seen: MachineState | null): boolean => seen !== null && (seen.state === 'ready' || seen.state === 'rendering')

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

export function pillWords(seen: MachineState | null, celebrate = false): string[] {
  if (seen === null) return [t('machine.pill_unknown')]
  const words = [stateWord(seen)]
  if (seen.state === 'starting' && (seen.step_name ?? '') !== '') words.push(seen.step_name as string)
  if (celebrate && running(seen)) words.push(t('machine.first_frame'))
  if (seen.hourly > 0 && ['starting', 'ready', 'rendering'].includes(seen.state)) words.push(t('machine.pill_price', { price: seen.hourly.toFixed(2) }))
  if (seen.state === 'rendering' && seen.per_minute > 0) words.push(t('machine.per_minute', { n: rate(seen.per_minute) }))
  if (seen.waiting > 0) words.push(t('machine.waiting', { n: seen.waiting }))
  return words
}

export function startsItself(seen: MachineState | null, screen: PillScreen, arrived: boolean, startedFor: number): boolean {
  if (seen === null || screen !== 'studio' || !seen.can_start) return false
  return arrived || seen.waiting > startedFor
}

const dotColour = (word: MachineWord | undefined): string => {
  if (word === 'trouble') return AMBER
  if (word === 'ready' || word === 'rendering') return GREEN
  if (word === 'starting' || word === 'stopping') return CREAM
  return cream(0.3)
}

const LINE = { font: `10.5px/1.6 ${mono}`, color: cream(0.62), fontVariantNumeric: 'tabular-nums' } as const
const SMALL_LINK = { font: `9.5px ${mono}`, letterSpacing: '.1em', color: cream(0.55), background: 'none', border: 'none', padding: 0, cursor: 'pointer', textDecoration: 'none' } as const
const ACTION = (colour: string, off: boolean) => ({
  font: `600 8.5px ${mono}`, letterSpacing: '.14em', color: off ? cream(0.35) : colour, background: 'transparent',
  border: `1px solid ${off ? cream(0.14) : colour}`, borderRadius: 99, padding: '7px 0', cursor: off ? 'default' : 'pointer', width: '100%',
})

export function StartProgress({ seen, now }: { seen: MachineState, now: number }) {
  const began = seen.began_at ?? null
  const estimate = seen.estimate_seconds ?? null
  const total = seen.files_total ?? null
  const done = Math.min(seen.files_done ?? 0, total ?? 0)
  return (
    <div className="machine-start" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {began !== null && (
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 10 }}>
          <span style={{ font: `600 26px/1 ${mono}`, color: CREAM, fontVariantNumeric: 'tabular-nums', animation: 'catPulse 2.8s infinite' }}>
            {elapsed(now - began)}
          </span>
          <span style={LINE}>{t('machine.elapsed')}</span>
        </div>
      )}
      {estimate !== null && <div style={LINE}>{t('machine.estimate', { n: Math.max(1, Math.round(estimate / 60)) })}</div>}
      {total !== null && total > 0 && (
        <div>
          <div aria-hidden="true" style={{ display: 'flex', flexWrap: 'wrap', gap: 4, margin: '2px 0 4px' }}>
            {Array.from({ length: total }, (_unused, index) => (
              <span key={index} style={{
                width: 11, height: 11, borderRadius: 2, boxSizing: 'border-box',
                border: `1.5px solid ${index < done ? CREAM : cream(0.35)}`,
                background: index < done ? CREAM : 'transparent',
                animation: index === done ? 'catPulse 1.4s infinite' : 'none',
              }} />
            ))}
          </div>
          <div style={LINE}>{t('machine.files', { done, total })}</div>
        </div>
      )}
    </div>
  )
}

export function MachinePanel({ seen, screen, busy, note, asking, reportWord, onStart, onStop, onConfirmStop, onCancelStop, onKeep, onSetup, onCopy, now = Date.now() / 1000, celebrate = false }: {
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
  celebrate?: boolean
}) {
  const stats = seen === null ? [] : [
    [t('machine.stat_per_minute'), seen.per_minute > 0 ? rate(seen.per_minute) : '—'],
    [t('machine.stat_rendering'), String(seen.rendering)],
    [t('machine.stat_waiting'), String(seen.waiting)],
    [t('machine.stat_writing'), String(seen.writing)],
  ]
  return (
    <div className="machine-panel" role="dialog" aria-label={t('machine.title')} style={{
      position: 'fixed', right: 14, bottom: 46, zIndex: 45, width: 'min(300px, calc(100vw - 28px))', boxSizing: 'border-box',
      background: 'rgba(29,25,22,.97)', border: `1px solid ${cream(0.14)}`, borderRadius: 10,
      boxShadow: '0 18px 44px rgba(0,0,0,.5)', padding: '14px 16px 12px', display: 'flex', flexDirection: 'column', gap: 11,
    }}>
      <div style={{ font: `600 9px ${mono}`, letterSpacing: '.18em', color: seen?.state === 'trouble' ? AMBER : CREAM }}>
        {seen === null ? t('machine.pill_unknown') : stateWord(seen)}
      </div>
      {celebrate && running(seen) && <div style={{ ...LINE, color: CREAM, fontWeight: 600 }}>{t('machine.first_frame')}</div>}
      {seen !== null && seen.said !== '' && <div style={{ ...LINE, color: seen.state === 'trouble' ? AMBER : cream(0.62) }}>{seen.said}</div>}
      {seen !== null && seen.state === 'starting' && <StartProgress seen={seen} now={now} />}
      {seen !== null && seen.gpu !== '' && (
        <div style={LINE}>
          <div>{t('machine.price', { gpu: seen.gpu, price: seen.hourly.toFixed(2) })}</div>
          {seen.spent !== null && <div>{t('machine.spent', { n: seen.spent.toFixed(2) })}</div>}
          {running(seen) && seen.idle_stop_at !== null && <div>{t('machine.idle_stop', { time: clock(seen.idle_stop_at) })}</div>}
          {running(seen) && seen.stop_for_good_at !== null && <div>{t('machine.final_stop', { time: clock(seen.stop_for_good_at) })}</div>}
        </div>
      )}
      {seen !== null && screen === 'studio' && seen.can_start && seen.quote != null && (
        <div style={LINE}>
          {seen.quote.gpu !== ''
            ? t('machine.price', { gpu: seen.quote.gpu, price: seen.quote.hourly.toFixed(2) })
            : t('machine.no_stock')}
        </div>
      )}
      {stats.length > 0 && (
        <div style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: '2px 12px', ...LINE }}>
          {stats.map(([label, value]) => [
            <span key={`${label}-l`} style={{ color: cream(0.45) }}>{label}</span>,
            <span key={`${label}-v`} style={{ textAlign: 'end', color: CREAM }}>{value}</span>,
          ])}
        </div>
      )}
      {seen !== null && seen.disk !== null && (
        <div style={LINE}>
          {typeof seen.disk.size_gb === 'number' && typeof seen.disk.monthly_usd === 'number'
            ? t('machine.disk', { gb: seen.disk.size_gb, n: seen.disk.monthly_usd.toFixed(2) })
            : t('machine.disk_new')}
          {' · '}
          <a href="https://console.runpod.io/user/storage" target="_blank" rel="noreferrer noopener" style={{ color: cream(0.5) }}>
            {t('machine.manage_disk')}
          </a>
        </div>
      )}
      {seen?.foreign.map((one) => (
        <div key={one.id} style={{ ...LINE, color: AMBER }}>
          {t('machine.foreign', { name: one.name, n: one.hourly.toFixed(2) })}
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
      {seen !== null && seen.keep_soon && (
        <button type="button" disabled={busy !== ''} onClick={onKeep} style={ACTION(AMBER, busy !== '')}>{t('machine.keep')}</button>
      )}
      {seen !== null && seen.can_stop && !asking && (
        <button type="button" disabled={busy !== ''} onClick={onStop} style={ACTION('#DF7F73', busy !== '')}>
          {busy === 'stop' ? t('machine.stopping') : t('machine.stop')}
        </button>
      )}
      {asking && (
        <>
          <div style={{ ...LINE, color: '#DF7F73' }}>{t('machine.stop_setup_warn')}</div>
          <button type="button" onClick={onConfirmStop} style={ACTION('#DF7F73', false)}>{t('machine.stop_setup')}</button>
          <button type="button" onClick={onCancelStop} style={ACTION(AMBER, false)}>{t('machine.keep_going')}</button>
        </>
      )}
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, borderTop: `1px solid ${cream(0.1)}`, paddingTop: 9 }}>
        <button type="button" onClick={onCopy} title={t('machine.copy_hint')} style={SMALL_LINK}>{reportWord}</button>
        <a href="/docs/user-guide/" target="_blank" rel="noopener noreferrer" aria-label={t('machine.help_hint')} style={SMALL_LINK}>{t('machine.help')}</a>
      </div>
    </div>
  )
}

export function MachinePill({ onSetup, screen, arrived, onArrived }: { onSetup: () => void, screen: PillScreen, arrived: boolean, onArrived: () => void }) {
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
  const sawStart = useRef(false)
  const lastFrame = useRef('')
  const [celebrate, setCelebrate] = useState(false)
  const [now, setNow] = useState(() => Date.now() / 1000)

  const look = useCallback(async (fresh = false): Promise<void> => {
    try {
      const query = [fresh ? 'fresh=1' : '', openRef.current ? 'quote=1' : ''].filter(Boolean).join('&')
      const answer = await api.get<MachineState>(`/api/setup/machine${query === '' ? '' : `?${query}`}`)
      setSeen(answer)
    } catch (cause) {
      trace('machine_poll_failed', shapeOf(cause))
    }
  }, [])

  useEffect(() => {
    if (seen === null) return
    const newest = seen.last_finished_at ?? ''
    if (seen.state === 'starting') {
      sawStart.current = true
      lastFrame.current = newest
      return
    }
    if (!sawStart.current || !running(seen)) return
    if (newest !== '' && newest !== lastFrame.current) {
      sawStart.current = false
      setCelebrate(true)
      const id = window.setTimeout(() => setCelebrate(false), CELEBRATE_MS)
      return () => window.clearTimeout(id)
    }
  }, [seen])
  useEffect(() => {
    if (seen?.state !== 'starting') return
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

  const moving = seen?.state === 'starting' || seen?.state === 'stopping' || seen?.state === 'rendering'
  return (
    <>
      <button type="button" className="machine-pill" aria-expanded={open} aria-label={t('machine.title')}
        onClick={() => setOpen((was) => !was)}
        style={{ ...systemPill, position: 'fixed', right: 14, bottom: 14, zIndex: 30 }}>
        <span style={{
          width: 5, height: 5, borderRadius: 99, flex: 'none', background: dotColour(seen?.state),
          animation: moving ? 'catPulse 1.4s infinite' : 'none',
        }} />
        {pillWords(seen, celebrate).map((word, index) => (
          <span key={word} className={index === 0 ? undefined : 'machine-pill-detail'}>{index === 0 ? word : `· ${word}`}</span>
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
          celebrate={celebrate}
        />
      )}
    </>
  )
}
