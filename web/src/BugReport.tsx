import { useEffect, useRef, useState } from 'react'
import type { CSSProperties, PointerEvent as ReactPointerEvent } from 'react'
import { api } from './api.ts'
import { copyText } from './catalog/clipboard.ts'
import { t } from './catalog/i18n.ts'
import { CREAM, cream, mono, sans, systemPill } from './catalog/ui.ts'
import { areaBetween, bigEnough, canCapture, grabArea, shareThisTab, stopSharing } from './capture.ts'
import type { Area } from './capture.ts'
import { shapeOf, trace } from './trace.ts'

const PANEL_WIDTH = 330

interface Made { text: string, title: string, issue_url: string }
type Stage = 'idle' | 'asking' | 'drawing' | 'saving'

const LABEL: CSSProperties = { font: `600 9px ${mono}`, letterSpacing: '.18em', color: CREAM }
const LINK: CSSProperties = { font: `9.5px ${mono}`, letterSpacing: '.1em', color: CREAM, background: 'none', border: 'none', padding: 0, cursor: 'pointer', textDecoration: 'underline', textUnderlineOffset: 3 }
const ACTION = (off: boolean): CSSProperties => ({
  font: `600 8.5px ${mono}`, letterSpacing: '.14em', color: off ? cream(0.35) : CREAM, background: 'transparent',
  border: `1px solid ${off ? cream(0.14) : CREAM}`, borderRadius: 99, padding: '8px 12px', cursor: off ? 'default' : 'pointer',
})
const SAID: CSSProperties = { font: `12.5px/1.5 ${sans}`, color: cream(0.82) }

function BugMark() {
  return (
    <svg width="18" height="18" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" aria-hidden="true">
      <ellipse cx="8" cy="9.5" rx="3.6" ry="4.4" />
      <path d="M5.6 5.6a2.4 2.4 0 0 1 4.8 0M8 5.4v8.5M4.4 8H1.8M11.6 8h2.6M4.6 11.3l-2.3 1.4M11.4 11.3l2.3 1.4M5 6.4 3 4.6M11 6.4l2-1.8" />
    </svg>
  )
}

export function BugButton({ right, inline = false }: { right?: string, inline?: boolean }) {
  const [open, setOpen] = useState(false)
  const placed: CSSProperties = inline
    ? {
      flex: 'none', width: 38, height: 38, padding: 0, display: 'flex', alignItems: 'center', justifyContent: 'center',
      background: 'none', border: 'none', borderLeft: `1px solid ${cream(0.16)}`, cursor: 'pointer',
      color: open ? CREAM : cream(0.62),
    }
    : {
      ...systemPill, position: 'fixed', right, bottom: 14, zIndex: 30, width: 32, height: 32, padding: 0,
      justifyContent: 'center', color: open ? CREAM : cream(0.62), borderColor: open ? CREAM : cream(0.12),
    }
  return (
    <>
      <button type="button" className="machine-bug" aria-label={t('bug.button')} aria-expanded={open}
        onClick={() => setOpen((was) => !was)} style={placed}>
        <BugMark />
      </button>
      {open && <BugPanel onClose={() => setOpen(false)} />}
    </>
  )
}

function Overlay({ onDone, onCancel }: { onDone: (area: Area) => void, onCancel: () => void }) {
  const [from, setFrom] = useState<{ x: number, y: number } | null>(null)
  const [to, setTo] = useState<{ x: number, y: number } | null>(null)
  useEffect(() => {
    const key = (event: KeyboardEvent) => { if (event.key === 'Escape') onCancel() }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [onCancel])
  const area = from !== null && to !== null ? areaBetween(from.x, from.y, to.x, to.y) : null
  return (
    <div className="bug-overlay" role="presentation"
      onPointerDown={(event) => {
        event.currentTarget.setPointerCapture(event.pointerId)
        setFrom({ x: event.clientX, y: event.clientY })
        setTo({ x: event.clientX, y: event.clientY })
      }}
      onPointerMove={(event) => { if (from !== null) setTo({ x: event.clientX, y: event.clientY }) }}
      onPointerUp={(event) => {
        if (from === null) return
        onDone(areaBetween(from.x, from.y, event.clientX, event.clientY))
      }}
      style={{ position: 'fixed', inset: 0, zIndex: 1000, cursor: 'crosshair', background: 'rgba(0,0,0,.14)', touchAction: 'none' }}>
      {area === null && (
        <div style={{
          position: 'fixed', top: 16, left: '50%', transform: 'translateX(-50%)', ...SAID, color: CREAM,
          background: 'rgba(29,25,22,.95)', border: `1px solid ${cream(0.3)}`, borderRadius: 99, padding: '7px 14px', pointerEvents: 'none',
        }}>{t('bug.drag')}</div>
      )}
      {area !== null && (
        <div style={{
          position: 'fixed', left: area.x, top: area.y, width: area.w, height: area.h, pointerEvents: 'none',
          border: `2px dashed ${CREAM}`, outline: '1px solid rgba(0,0,0,.7)', boxSizing: 'border-box',
        }} />
      )}
    </div>
  )
}

export function BugPanel({ onClose }: { onClose: () => void }) {
  const [stage, setStage] = useState<Stage>('idle')
  const [shot, setShot] = useState('')
  const [shotNote, setShotNote] = useState('')
  const [comment, setComment] = useState('')
  const [making, setMaking] = useState<'idle' | 'busy' | 'done' | 'failed'>('idle')
  const [made, setMade] = useState<Made | null>(null)
  const [copied, setCopied] = useState<boolean | null>(null)
  const [folderNote, setFolderNote] = useState('')
  const [place, setPlace] = useState<{ left: number, top: number } | null>(null)
  const stream = useRef<MediaStream | null>(null)
  const panel = useRef<HTMLDivElement | null>(null)
  const grip = useRef<{ dx: number, dy: number } | null>(null)

  const release = () => { stopSharing(stream.current); stream.current = null }
  useEffect(() => release, [])
  useEffect(() => {
    if (stage !== 'idle') return
    const key = (event: KeyboardEvent) => { if (event.key === 'Escape') { release(); onClose() } }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [stage, onClose])

  const cancel = () => { release(); setStage('idle') }
  const capture = async () => {
    setShotNote('')
    if (!canCapture()) { setShotNote(t('bug.capture_refused')); return }
    setStage('asking')
    try {
      stream.current = await shareThisTab()
    } catch (cause) {
      trace('bug_capture_refused', shapeOf(cause))
      setStage('idle')
      setShotNote(t('bug.capture_refused'))
      return
    }
    stream.current.getVideoTracks()[0]?.addEventListener('ended', cancel)
    setStage('drawing')
  }
  const drawn = async (area: Area) => {
    const live = stream.current
    if (live === null || !bigEnough(area)) { cancel(); return }
    setStage('saving')
    try {
      await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))
      const picture = await grabArea(live, area)
      release()
      const response = await fetch('/api/support/screenshot', { method: 'POST', headers: { 'content-type': 'image/png' }, body: picture })
      const body = await response.json() as { name?: string }
      if (!response.ok || typeof body.name !== 'string') throw new Error(`screenshot ${response.status}`)
      setShot(body.name)
    } catch (cause) {
      trace('bug_capture_failed', shapeOf(cause))
      setShotNote(t('bug.capture_failed'))
    } finally {
      release()
      setStage('idle')
    }
  }
  const make = async () => {
    setMaking('busy')
    setCopied(null)
    setFolderNote('')
    try {
      const errors = Array.from(document.querySelectorAll('[role="alert"]'))
        .map((one) => (one.textContent ?? '').trim()).filter((one) => one !== '').slice(0, 20)
      const answer = await api.post<Made>('/api/support/report', {
        comment, screenshot: shot, screen: `${window.location.pathname}${window.location.hash}`, errors,
      })
      setMade(answer)
      try {
        await copyText(answer.text)
        setCopied(true)
      } catch {
        setCopied(false)
      }
      setMaking('done')
    } catch (cause) {
      trace('bug_report_failed', shapeOf(cause))
      setMaking('failed')
    }
  }
  const openFolder = async () => {
    try {
      const answer = await api.post<{ opened: boolean, path: string }>('/api/support/open-folder', {})
      setFolderNote(answer.opened ? '' : t('bug.folder_at', { path: answer.path }))
    } catch {
      setFolderNote(t('bug.capture_failed'))
    }
  }
  const grab = (event: ReactPointerEvent<HTMLDivElement>) => {
    if ((event.target as HTMLElement).closest('button') !== null || panel.current === null) return
    const box = panel.current.getBoundingClientRect()
    grip.current = { dx: event.clientX - box.left, dy: event.clientY - box.top }
    event.currentTarget.setPointerCapture(event.pointerId)
  }
  const drag = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (grip.current === null || panel.current === null) return
    const box = panel.current.getBoundingClientRect()
    setPlace({
      left: Math.max(0, Math.min(window.innerWidth - box.width, event.clientX - grip.current.dx)),
      top: Math.max(0, Math.min(window.innerHeight - box.height, event.clientY - grip.current.dy)),
    })
  }

  const shown = stage === 'idle' || stage === 'asking'
  const busy = stage !== 'idle' || making === 'busy'
  return (
    <>
      <div ref={panel} className="bug-panel" role="dialog" aria-label={t('bug.button')} style={{
        position: 'fixed', zIndex: 46, width: `min(${PANEL_WIDTH}px, calc(100vw - 28px))`, boxSizing: 'border-box',
        ...(place === null ? { right: 14, bottom: 72 } : { left: place.left, top: place.top }),
        visibility: shown ? 'visible' : 'hidden',
        background: 'rgba(29,25,22,.97)', border: `1px solid ${cream(0.14)}`, borderRadius: 10,
        boxShadow: '0 18px 44px rgba(0,0,0,.5)', padding: '0 16px 14px', display: 'flex', flexDirection: 'column', gap: 11,
      }}>
        <div onPointerDown={grab} onPointerMove={drag} onPointerUp={() => { grip.current = null }}
          style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '12px 0 2px', cursor: 'grab', touchAction: 'none' }}>
          <span style={LABEL}>{t('bug.title')}</span>
          <button type="button" aria-label={t('bug.close')} onClick={() => { release(); onClose() }}
            style={{ ...LINK, textDecoration: 'none', font: `13px ${mono}` }}>✕</button>
        </div>
        <div style={SAID}>{t('bug.lead')}</div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
          <button type="button" disabled={busy} onClick={() => void capture()} style={ACTION(busy)}>
            {shot === '' ? t('bug.capture') : t('bug.capture_again')}
          </button>
          {shot !== '' && <span style={{ ...SAID, font: `11px ${mono}` }}>✓ {shot}</span>}
        </div>
        {shotNote !== '' && <div style={SAID}>{shotNote}</div>}
        <textarea value={comment} rows={4} placeholder={t('bug.comment')} aria-label={t('bug.comment')}
          onChange={(event) => setComment(event.target.value)}
          style={{
            font: `13px/1.5 ${sans}`, color: CREAM, background: 'rgba(0,0,0,.25)', border: `1px solid ${cream(0.2)}`,
            borderRadius: 6, padding: '8px 10px', resize: 'vertical', outline: 'none',
          }} />
        <button type="button" disabled={busy} onClick={() => void make()} style={{ ...ACTION(busy), width: '100%' }}>
          {making === 'busy' ? t('bug.building') : t('bug.make')}
        </button>
        {making === 'failed' && <div style={SAID}>{t('bug.failed')}</div>}
        {making === 'done' && made !== null && (
          <>
            <div style={SAID}>{copied ? `✓ ${t('bug.copied')}` : t('bug.copy_failed')}</div>
            {copied === false && (
              <textarea readOnly value={made.text} rows={6} aria-label={t('bug.copy_failed')}
                onFocus={(event) => event.currentTarget.select()}
                style={{ font: `11px/1.45 ${mono}`, color: CREAM, background: 'rgba(0,0,0,.25)', border: `1px solid ${cream(0.2)}`, borderRadius: 6, padding: 8 }} />
            )}
            <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', borderTop: `1px solid ${cream(0.1)}`, paddingTop: 10 }}>
              {made.issue_url !== '' && <a href={made.issue_url} target="_blank" rel="noopener noreferrer" style={LINK}>{t('bug.github')}</a>}
              {shot !== '' && <button type="button" onClick={() => void openFolder()} style={LINK}>{t('bug.folder')}</button>}
            </div>
            {folderNote !== '' && <div style={{ ...SAID, wordBreak: 'break-all' }}>{folderNote}</div>}
          </>
        )}
      </div>
      {stage === 'drawing' && <Overlay onDone={(area) => void drawn(area)} onCancel={cancel} />}
    </>
  )
}
