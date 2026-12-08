import { Component, useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { ApiError, api } from './api.ts'
import { locale, t } from './catalog/i18n.ts'
import { AMBER, CREAM, cream, mono, sans, systemPill } from './catalog/ui.ts'
import { shapeOf, trace } from './trace.ts'
import { BugButton } from './BugReport.tsx'

export const MACHINE_CHANGED = 'castmaker:machine-changed'
export const MACHINE_START = 'castmaker:machine-start'

const LOOK_BUSY_MS = 4000
const LOOK_QUIET_MS = 20000
const NEW_MS = 4000
const IDLE_MINUTES = 15
const LEASE_SECONDS = IDLE_MINUTES * 60
export const WIDE = 'min(340px, calc(100vw - 28px))'
const STOP_RED = '#DF7F73'
const CORAL = '#E07A5F'
const GREEN = '#8FBF7F'
const EMPTY_RING = '#3A332C'
export const CLUSTER = 196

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
  run_per_image?: number | null
  today?: number | null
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

export function startsItself(seen: MachineState | null, screen: PillScreen, startedFor: number): boolean {
  if (seen === null || screen !== 'studio' || !seen.can_start) return false
  return seen.waiting > startedFor
}

export function pillFigure(seen: MachineState | null, now = Date.now() / 1000): { big: string, small: string } {
  if (seen === null) return { big: t('machine.pill_unknown'), small: '' }
  switch (seen.state) {
    case 'starting': return {
      big: seen.steps > 0 ? `${seen.step}/${seen.steps}` : t('machine.fig_starting'),
      small: seen.began_at != null ? `· ${elapsed(now - seen.began_at)}` : '',
    }
    case 'rendering': return { big: money(seen.spent ?? 0), small: '' }
    case 'ready': return seen.idle_stop_at != null
      ? { big: elapsed(seen.idle_stop_at - now), small: t('machine.fig_left') }
      : { big: money(seen.spent ?? 0), small: '' }
    case 'stopping': return { big: t('machine.fig_stopping'), small: '' }
    case 'trouble': return { big: t('machine.fig_trouble'), small: '' }
    default: return finite(seen.today) && seen.today > 0
      ? { big: money(seen.today), small: t('machine.fig_today') }
      : { big: t('machine.fig_off'), small: '' }
  }
}

export function perImageLine(seen: MachineState): string {
  const session = seen.run_per_image ?? null
  const lifetime = seen.per_image ?? null
  const parts = [
    session !== null ? t('machine.per_image_session', { money: money(session) }) : '',
    lifetime !== null ? t('machine.per_image_lifetime', { money: money(lifetime) }) : '',
  ].filter(Boolean)
  return parts.join(' · ')
}

const RADIUS = 10
const AROUND = 2 * Math.PI * RADIUS

function Arc({ from, length, colour, width, pulse = false }: { from: number, length: number, colour: string, width: number, pulse?: boolean }) {
  return (
    <circle cx="13" cy="13" r={RADIUS} fill="none" stroke={colour} strokeWidth={width}
      strokeDasharray={`${Math.max(0, length)} ${AROUND}`} strokeDashoffset={-from} transform="rotate(-90 13 13)"
      className={pulse ? 'machine-pulse' : undefined} />
  )
}

export function Ring({ seen, now }: { seen: MachineState | null, now: number }) {
  const word = seen?.state
  const count = seen !== null && seen.steps > 0 ? seen.steps : 6
  const segment = AROUND / count
  let marks = <Arc from={0} length={AROUND} colour={EMPTY_RING} width={3} />
  if (seen !== null && word === 'starting') {
    const done = Math.max(0, seen.step - 1)
    marks = <>{Array.from({ length: count }, (_unused, index) => (
      <Arc key={index} from={index * segment + 1.5} length={segment - 3} width={3.5}
        colour={index < done ? AMBER : index === done ? `${AMBER}88` : EMPTY_RING} pulse={index === done} />
    ))}</>
  } else if (word === 'rendering') {
    marks = <>
      <Arc from={0} length={AROUND} colour={AMBER} width={3.5} />
      <circle cx="13" cy="13" r="4" fill={AMBER} className="machine-pulse" />
    </>
  } else if (seen !== null && word === 'ready') {
    const left = seen.idle_stop_at == null ? 1 : Math.min(1, Math.max(0, (seen.idle_stop_at - now) / LEASE_SECONDS))
    marks = <>
      <Arc from={0} length={AROUND} colour={`${GREEN}33`} width={3} />
      <Arc from={0} length={AROUND * left} colour={GREEN} width={3.5} />
    </>
  } else if (word === 'stopping') {
    marks = <circle cx="13" cy="13" r={RADIUS} fill="none" stroke={cream(0.7)} strokeWidth={3} strokeDasharray="4 4" />
  } else if (word === 'trouble') {
    marks = <>
      <Arc from={0} length={AROUND} colour={CORAL} width={3.5} />
      <text x="13" y="18" textAnchor="middle" fill={CORAL} style={{ font: `700 13px ${mono}` }}>!</text>
    </>
  }
  return <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true" style={{ flex: 'none' }}>{marks}</svg>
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
  const perImage = seen?.run_per_image ?? seen?.per_image ?? null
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
      position: 'fixed', right: 14, bottom: 72, zIndex: 45, width: WIDE, boxSizing: 'border-box',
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
              <span style={BIG}>{money(seen.spent ?? 0)}</span>
              <span style={WORD}>{t('machine.spent_session')}</span>
            </div>
            {seen.per_minute > 0 && <div style={{ ...MID, marginTop: 7 }}>{t('machine.per_hour', { n: perHour(seen) })}</div>}
          </div>
          <Figures items={[
            [String(seen.images ?? 0), t('machine.done')],
            [String(seen.waiting + seen.rendering), t('machine.waiting_word')],
          ]} />
          {perImageLine(seen) !== '' && <div className="machine-per-image" style={{ ...LINE, color: CREAM }}>{perImageLine(seen)}</div>}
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
          {perImageLine(seen) !== '' && <div className="machine-per-image" style={LINE}>{perImageLine(seen)}</div>}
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

const STACK_H = 138

function frameLabel(frame: MachineFrame): string {
  return [frame.place, frame.name].filter(Boolean).join(' · ')
}

function hide(event: { currentTarget: HTMLImageElement }): void {
  (event.currentTarget.closest('a') as HTMLElement | null)?.style.setProperty('display', 'none')
}

export function FrameStack({ frames, total, dim = false, fresh = false }: { frames: MachineFrame[], total: number, dim?: boolean, fresh?: boolean }) {
  const [fanned, setFanned] = useState(false)
  if (frames.length === 0) return null
  const more = Math.max(0, total - 1)
  const top = frames[0]!
  const card = (frame: MachineFrame, index: number) => (
    <img src={frame.file} alt="" loading="lazy" onError={hide} style={{
      display: 'block', width: '100%', height: '100%', objectFit: 'cover', borderRadius: index === 0 ? 12 : 9,
    }} />
  )
  if (fanned) {
    const five = frames.slice(0, 5).reverse()
    return (
      <div className="machine-frames machine-fan" onMouseLeave={() => setFanned(false)} style={{
        position: 'absolute', right: 0, bottom: '100%', marginBottom: 8, height: STACK_H,
        display: 'flex', gap: 6, alignItems: 'flex-end', justifyContent: 'flex-end',
      }}>
        {five.map((frame, index) => {
          const newest = index === five.length - 1
          return (
            <a key={frame.file} href={frame.href} aria-label={frameLabel(frame)} title={frameLabel(frame)} style={{
              flex: 'none', width: newest ? 96 : 58, height: newest ? 130 : 78, borderRadius: 9, overflow: 'hidden', boxSizing: 'border-box',
              border: newest ? `2px solid ${CREAM}` : `1px solid ${cream(0.25)}`, boxShadow: '0 6px 16px rgba(0,0,0,.45)',
            }}>{card(frame, 1)}</a>
          )
        })}
      </div>
    )
  }
  return (
    <div className={`machine-frames${dim ? ' machine-dim' : ''}`} onMouseEnter={() => setFanned(true)} style={{
      position: 'relative', height: STACK_H, marginBottom: 8, filter: dim ? 'brightness(.6)' : undefined,
    }}>
      {frames.slice(1, 3).reverse().map((frame) => {
        const depth = frames.indexOf(frame)
        return (
          <div key={frame.file} aria-hidden="true" style={{
            position: 'absolute', inset: 0, borderRadius: 12, overflow: 'hidden', border: `1px solid ${cream(0.25)}`,
            boxShadow: '0 6px 16px rgba(0,0,0,.45)',
            transform: depth === 2 ? 'translate(-14px,-10px) rotate(-6deg) scale(.94)' : 'translate(-7px,-5px) rotate(-3deg) scale(.97)',
            filter: depth === 2 ? 'brightness(.55)' : 'brightness(.75)',
          }}>{card(frame, depth)}</div>
        )
      })}
      <a key={top.file} href={top.href} className={`machine-frame${fresh ? ' machine-fresh' : ''}`} aria-label={frameLabel(top)} title={frameLabel(top)} style={{
        position: 'absolute', inset: 0, borderRadius: 12, overflow: 'hidden', boxSizing: 'border-box',
        border: fresh ? `2px solid ${AMBER}` : `1px solid ${cream(0.25)}`, boxShadow: '0 6px 16px rgba(0,0,0,.45)',
      }}>
        {card(top, 0)}
        {more > 0 && <span style={{
          position: 'absolute', right: 8, top: 8, background: 'rgba(20,17,14,.86)', border: `1px solid ${cream(0.25)}`,
          borderRadius: 8, font: `700 13px ${mono}`, color: CREAM, padding: '3px 7px', fontVariantNumeric: 'tabular-nums',
        }}>+{more}</span>}
        {fresh && <span style={{
          position: 'absolute', left: 8, top: 8, background: AMBER, color: '#1A1714', borderRadius: 8,
          font: `700 13px ${mono}`, padding: '3px 7px',
        }}>{t('machine.new')}</span>}
      </a>
    </div>
  )
}

function LiveMachinePill({ onSetup, screen }: PillProps) {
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
  const [fresh, setFresh] = useState(false)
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
    setFresh(true)
  }, [seen])
  useEffect(() => {
    if (!fresh) return
    const id = window.setTimeout(() => setFresh(false), NEW_MS)
    return () => window.clearTimeout(id)
  }, [fresh])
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
      const inside = (event.target as Element | null)?.closest?.('.machine-panel, .machine-pill-open')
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
    if (autoBusy.current || busy !== '' || !startsItself(seen, screen, startedFor.current)) return
    startedFor.current = seen.waiting
    autoBusy.current = true
    void start().then((done) => {
      autoBusy.current = false
      if (!done) setOpen(true)
    })
  }, [seen, screen])

  useEffect(() => {
    const asked = (): void => {
      setOpen(true)
      if (busy !== '' || autoBusy.current || (seen !== null && seen.state !== 'off' && seen.state !== 'trouble')) return
      autoBusy.current = true
      void start().finally(() => { autoBusy.current = false })
    }
    window.addEventListener(MACHINE_START, asked)
    return () => window.removeEventListener(MACHINE_START, asked)
  }, [seen, busy])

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

  const frames = screen === 'studio' ? (seen?.frames ?? []) : []
  const lit = seen !== null && seen.state !== 'off'
  const dim = !running(seen)
  const total = running(seen) ? (seen?.images ?? frames.length) : (seen?.last_run?.images ?? frames.length)
  const figure = pillFigure(seen, now)
  return (
    <>
      <div className="machine-cluster" style={{
        position: 'fixed', right: 14, bottom: 14, zIndex: 30, width: CLUSTER, display: 'flex', flexDirection: 'column',
      }}>
        <FrameStack frames={frames} total={total} dim={dim} fresh={fresh && !dim} />
        <div className="machine-pill" style={{
          ...systemPill, position: 'relative', width: '100%', height: 50, boxSizing: 'border-box', borderRadius: 14,
          padding: '0 6px 0 0', gap: 0, overflow: 'hidden',
        }}>
          <button type="button" className="machine-pill-open" aria-expanded={open} aria-label={[t('machine.title'), ...pillWords(seen, now)].join(' · ')}
            onClick={() => setOpen((was) => !was)}
            style={{
              flex: 1, minWidth: 0, height: '100%', display: 'flex', alignItems: 'center', gap: 10, padding: '0 10px 0 14px',
              background: 'none', border: 'none', cursor: 'pointer', whiteSpace: 'nowrap', overflow: 'hidden',
              color: seen?.state === 'trouble' ? CORAL : lit ? CREAM : cream(0.62),
            }}>
            <Ring seen={seen} now={now} />
            <span className="machine-figure" style={{ font: `700 19px ${sans}`, fontVariantNumeric: 'tabular-nums', overflow: 'hidden', textOverflow: 'ellipsis' }}>
              {figure.big}
              {figure.small !== '' && <small style={{ font: `13px ${mono}`, letterSpacing: '.06em', color: cream(0.7), marginLeft: 6 }}>{figure.small}</small>}
            </span>
          </button>
          <BugButton inline />
        </div>
      </div>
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
