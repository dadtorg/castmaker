/*
  Setup with your own ComfyUI: the screens approved on 2026-12-11
  (the approved mock-up of these screens is kept in the private workshop).

  1. Found      Did Castmaker find my ComfyUI?        One found, two found (pick one), none (start it).
  2. Card       Can my card run Krea 2?               Memory and free disk against what Krea 2 needs.
  3. Approve    What will Castmaker put in it?        Files, folders, sizes, node packs, Python packages.
  4. Download   How far along is it?                  The overall bar, the speed, each file.
  5. Restart    What do I do now?                     How, for this install, and the moments watched.
  6. First      Does it work?                         The existing first-frame screen (Onboard Finished).

  Everything drawn comes from the ladder's `local` view (server/local_comfy.py view)
  and the adopt job's detail (server/local_comfy.py fix).
*/
import { useEffect, useState, type ReactNode } from 'react'
import { Frame } from './Frame.tsx'
import { Entry, Installing, Status, Ticker, Trouble } from './parts.tsx'
import { brass, button, ground, ink, sev, type } from './look.ts'
import type { Action, Field, FoundComfy, JobState, LocalView } from './wire.ts'

export const LOCAL_EYEBROW = 'YOUR COMFYUI'
const POLL_MS = 3000

const INSTALL_NAME: Record<string, string> = {
  desktop: 'Comfy Desktop',
  portable: 'Portable',
  manual: 'Installed by hand',
}

const HOW_TO_RESTART: Record<string, ReactNode> = {
  desktop: 'Quit it from its menu, then open it again.',
  portable: <>Close its window, then run <Mono>run_nvidia_gpu.bat</Mono> again.</>,
  manual: 'Stop it in its window, then start it the way you always do.',
}

function Mono({ children }: { children: ReactNode }) {
  return <span style={{ font: `13px ${type.machine}`, color: ink(0.88) }}>{children}</span>
}

function Record({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column' }}>
      {rows.map(([field, value]) => (
        <div key={field} style={{
          display: 'grid', gridTemplateColumns: '150px 1fr', gap: 16, alignItems: 'baseline',
          padding: '11px 0', borderTop: `1px solid ${ink(0.08)}`,
        }}>
          <span style={{ font: `14px ${type.ui}`, color: ink(0.62) }}>{field}</span>
          <span style={{ font: `14px/1.5 ${type.ui}`, color: ink(0.92), wordBreak: 'break-word' }}>{value}</span>
        </div>
      ))}
    </div>
  )
}

function Heading({ children }: { children: ReactNode }) {
  return <div style={{ font: `600 14px ${type.ui}`, color: ink(0.9), margin: '0 0 10px' }}>{children}</div>
}

// A forward button that cannot be pressed yet is drawn quiet, never faded: faded text fails contrast.
const forward = (off: boolean) => ({ ...button(off ? 'quiet' : 'forward'), cursor: off ? 'not-allowed' : 'pointer' })

const gb = (bytes: number): string => {
  const value = bytes / 1e9
  return value >= 1 ? `${value.toFixed(2)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`
}

/* ---------------------------------------------------------------- 1. Found */

function Option({ on, title, detail, onPick }: { on: boolean, title: string, detail: string, onPick: () => void }) {
  return (
    <button type="button" role="radio" aria-checked={on} onClick={onPick} style={{
      textAlign: 'left', display: 'grid', gridTemplateColumns: '18px 1fr', gap: 14, alignItems: 'start',
      padding: '16px 20px', borderRadius: 3, cursor: 'pointer',
      background: on ? ink(0.055) : 'transparent', border: `1px solid ${on ? ink(0.34) : ink(0.11)}`,
    }}>
      <span aria-hidden style={{
        width: 14, height: 14, borderRadius: 99, marginTop: 3,
        border: `1px solid ${on ? brass : ink(0.34)}`, background: on ? brass : 'transparent',
        boxShadow: on ? `inset 0 0 0 3px ${ground.base}` : 'none',
      }} />
      <span style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <span style={{ font: `15px ${type.ui}`, color: ink(0.92) }}>{title}</span>
        <span style={{ font: `14px ${type.ui}`, color: ink(0.62) }}>{detail}</span>
      </span>
    </button>
  )
}

const cardShort = (one: FoundComfy): string =>
  one.card === '' ? 'no graphics card' : one.card.replace(/^NVIDIA GeForce /, '')

export function LocalFound({ local, field, probe, warn, step, of, version, busy, said, onSave, onReload, onNext, onBack }: {
  local: LocalView
  warn: string
  field: Field | undefined
  probe: Action | undefined
  step: number
  of: number
  version: string
  busy: boolean
  said: string
  onSave: (values: Record<string, string>, then?: Action) => Promise<boolean>
  onReload: () => void
  onNext: () => void
  onBack: () => void
}) {
  const found = local.found
  const [picked, setPicked] = useState('')
  const [typing, setTyping] = useState(false)
  const [address, setAddress] = useState('')
  const [lookedAt, setLookedAt] = useState(Date.now())
  const [now, setNow] = useState(Date.now())
  const none = found.length === 0

  // Castmaker keeps looking while nothing answers; the ladder reload runs the scan.
  useEffect(() => {
    if (!none || typing) return
    const timer = setInterval(() => { onReload(); setLookedAt(Date.now()) }, POLL_MS)
    const tick = setInterval(() => setNow(Date.now()), 1000)
    return () => { clearInterval(timer); clearInterval(tick) }
  }, [none, typing, onReload])

  const chosen = found.find((one) => one.url === picked)
    ?? found.find((one) => one.chosen) ?? found[0]

  const useIt = async (url: string): Promise<void> => {
    const same = url.replace(/\/$/, '') === local.configured.replace(/\/$/, '')
    const kept = same && local.error === '' ? true : await onSave({ COMFY_URL: url }, probe)
    if (kept) onNext()
  }

  if (typing) {
    return (
      <Frame step={step} of={of} eyebrow={LOCAL_EYEBROW} question="Where is your ComfyUI?" version={version}
        footer={<>
          <button type="button" style={forward(busy || address.trim() === '')} disabled={busy || address.trim() === ''}
            onClick={() => void useIt(address.trim())}>{busy ? 'TESTING' : 'TEST AND CONTINUE'}</button>
          <button type="button" style={button('quiet')} onClick={() => setTyping(false)}>BACK</button>
        </>}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <Entry label="Address" value={address} onChange={setAddress} autoFocus
            placeholder={field?.placeholder || 'http://127.0.0.1:8188'} />
          {said !== '' && <Status tone="trouble">{said}</Status>}
        </div>
      </Frame>
    )
  }

  if (none) {
    const ago = Math.max(0, Math.round((now - lookedAt) / 1000))
    return (
      <Frame step={step} of={of} eyebrow={LOCAL_EYEBROW} question="Start ComfyUI." version={version}
        footer={<>
          <button type="button" style={button('quiet')} onClick={() => { setAddress(local.configured); setTyping(true) }}>TYPE ITS ADDRESS</button>
          <button type="button" style={button('quiet')} onClick={onBack}>BACK</button>
        </>}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <Status tone="attention">No ComfyUI answers on this computer yet. Castmaker looks again every 3 seconds.</Status>
          <Record rows={[
            ['Ports watched', <Mono>8188 · 8000 · 8189 · 8190</Mono>],
            ['Last look', `${ago} s ago`],
          ]} />
        </div>
      </Frame>
    )
  }

  const one = chosen as FoundComfy
  const footer = <>
    <button type="button" style={forward(busy)} disabled={busy}
      onClick={() => void useIt(one.url)}>{busy ? 'TESTING' : 'CONTINUE'}</button>
    <button type="button" style={button('quiet')} onClick={() => { setAddress(local.configured); setTyping(true) }}>USE ANOTHER ADDRESS</button>
  </>

  if (found.length > 1) {
    return (
      <Frame step={step} of={of} eyebrow={LOCAL_EYEBROW} version={version} footer={footer}
        question={`Castmaker found ${found.length === 2 ? 'two' : found.length} ComfyUIs. Which one?`}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
          <div role="radiogroup" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {found.map((each) => (
              <Option key={each.url} on={each.url === one.url} onPick={() => setPicked(each.url)}
                title={`ComfyUI ${each.version || ''} at ${each.address}`.replace('  ', ' ')}
                detail={`${INSTALL_NAME[each.install] ?? each.install} · ${cardShort(each)}`} />
            ))}
          </div>
          {said !== '' && <Status tone="trouble">{said}</Status>}
        </div>
      </Frame>
    )
  }

  return (
    <Frame step={step} of={of} eyebrow={LOCAL_EYEBROW} question="Castmaker found your ComfyUI." version={version} footer={footer}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 30 }}>
        <Record rows={[
          ['Address', <Mono>{one.address}</Mono>],
          ['Version', one.version === '' ? 'Not reported' : `ComfyUI ${one.version}`],
          ['Installed as', INSTALL_NAME[one.install] ?? one.install],
        ]} />
        <Record rows={[
          ['Models', one.models === '' ? 'Not reported' : <Mono>{one.models}</Mono>],
          ['Node packs', one.nodes === '' ? 'Not reported' : <Mono>{one.nodes}</Mono>],
          ['Python', <Mono>{one.python === '' ? 'Not reported' : `${one.python}, ComfyUI's own`}</Mono>],
        ]} />
        {warn !== '' && <Status tone="attention">{warn}</Status>}
        {said !== '' && <Status tone="trouble">{said}</Status>}
      </div>
    </Frame>
  )
}

/* ----------------------------------------------------------------- 2. Card */

function Measure({ label, have, need, unit, ok }: { label: string, have: number, need: number, unit: string, ok: boolean }) {
  const top = Math.max(have, need, 0.01) * 1.12
  const fill = (have / top) * 100
  const mark = (need / top) * 100
  return (
    <div style={{ display: 'grid', gridTemplateColumns: '150px 1fr', gap: 16, alignItems: 'center', padding: '14px 0', borderTop: `1px solid ${ink(0.08)}` }}>
      <span style={{ font: `14px ${type.ui}`, color: ink(0.62) }}>{label}</span>
      <span style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        <span style={{ position: 'relative', height: 10, borderRadius: 2, background: ink(0.08) }}>
          <span style={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: `${fill}%`, borderRadius: 2, background: ok ? brass : sev.trouble }} />
          <span style={{ position: 'absolute', left: `${mark}%`, top: -4, bottom: -4, width: 2, background: ink(0.85) }} />
        </span>
        <span style={{ font: `14px ${type.ui}`, color: ink(0.62), fontVariantNumeric: 'tabular-nums' }}>
          <b style={{ color: ink(0.95), fontWeight: 600 }}>{have} {unit}</b>
          {'  ·  '}Krea 2 needs {need} {unit}
        </span>
      </span>
    </div>
  )
}

export function LocalCard({ local, step, of, version, onNext, onBack, onRent }: {
  local: LocalView
  step: number
  of: number
  version: string
  onNext: () => void
  onBack: () => void
  onRent: () => void
}) {
  const card = local.card
  if (card === null) {
    return (
      <Frame step={step} of={of} eyebrow={LOCAL_EYEBROW} question="Castmaker cannot read your card." version={version}
        footer={<button type="button" style={button('quiet')} onClick={onBack}>BACK</button>}>
        <Status tone="trouble">{local.error || 'Your ComfyUI did not answer. Start it, then come back.'}</Status>
      </Frame>
    )
  }
  const question = {
    ready: 'Your card runs Krea 2 at full quality.',
    small: 'Your card has too little memory for Krea 2.',
    apple: 'Your Mac runs Krea 2, slowly.',
    none: 'Your ComfyUI has no graphics card.',
  }[card.verdict]
  const blocked = card.verdict === 'small' || card.verdict === 'none'
  const diskShort = !card.disk_ok
  return (
    <Frame step={step} of={of} eyebrow={LOCAL_EYEBROW} question={diskShort && !blocked ? 'Your disk is too full for Krea 2.' : question} version={version}
      footer={blocked
        ? <>
            <button type="button" style={button('forward')} onClick={onRent}>RENT A GPU INSTEAD</button>
            <button type="button" style={button('quiet')} onClick={onBack}>BACK</button>
          </>
        : <>
            <button type="button" style={forward(diskShort)} disabled={diskShort} onClick={onNext}>CONTINUE</button>
            <button type="button" style={button('quiet')} onClick={onBack}>BACK</button>
          </>}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 30 }}>
        <div>
          <Record rows={[['Card', card.name]]} />
          {card.kind !== 'none' && (
            <Measure label={card.kind === 'apple' ? 'Shared memory' : 'Graphics memory'} have={card.memory_gb}
              need={card.need_gb} unit="GB" ok={card.verdict !== 'small'} />
          )}
          {card.disk_free_gb > 0 && card.disk_need_gb > 0 && (
            <Measure label="Free disk" have={card.disk_free_gb} need={card.disk_need_gb} unit="GB" ok={card.disk_ok} />
          )}
        </div>
        {card.verdict === 'apple' && (
          <Status tone="attention">A frame takes minutes on an Apple chip, and it will not match a rented machine's frame pixel for pixel.</Status>
        )}
        {card.verdict === 'small' && (
          <Status tone="trouble">Krea 2 needs {card.need_gb} GB of graphics memory. A rented GPU has it, billed by the hour.</Status>
        )}
        {card.verdict === 'none' && (
          <Status tone="trouble">ComfyUI renders on the processor, and a frame takes many minutes. A rented GPU is billed by the hour.</Status>
        )}
        {diskShort && !blocked && (
          <Status tone="trouble">Free {Math.ceil(card.disk_need_gb - card.disk_free_gb)} GB on the drive that holds your models, then come back.</Status>
        )}
      </div>
    </Frame>
  )
}

/* -------------------------------------------------------------- 3. Approve */

function FileRow({ name, folder, right }: { name: string, folder: string, right: ReactNode }) {
  return (
    <div style={{
      display: 'grid', gridTemplateColumns: '1fr auto', gap: 16, alignItems: 'baseline',
      padding: '10px 0', borderTop: `1px solid ${ink(0.08)}`, minHeight: 44, boxSizing: 'border-box',
    }}>
      <span style={{ display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0 }}>
        <span style={{ font: `13px ${type.machine}`, color: ink(0.92), wordBreak: 'break-all' }}>{name}</span>
        <span style={{ font: `14px ${type.ui}`, color: ink(0.62) }}>{folder}</span>
      </span>
      <span style={{ font: `14px ${type.ui}`, color: ink(0.92), fontVariantNumeric: 'tabular-nums', textAlign: 'right' }}>{right}</span>
    </div>
  )
}

const count = (n: number, one: string, many: string): string => `${n} ${n === 1 ? one : many}`

export function LocalApprove({ local, fields, action, step, of, version, busy, said, onSave, onRun, onNext, onBack }: {
  local: LocalView
  fields: Field[]
  action: Action | undefined
  step: number
  of: number
  version: string
  busy: boolean
  said: string
  onSave: (values: Record<string, string>) => Promise<boolean>
  onRun: (action: Action) => void
  onNext: () => void
  onBack: () => void
}) {
  const [draft, setDraft] = useState<Record<string, string>>({})
  const plan = local.approve
  if (plan === null) {
    return (
      <Frame step={step} of={of} eyebrow={LOCAL_EYEBROW} question="Castmaker cannot read your ComfyUI." version={version}
        footer={<button type="button" style={button('quiet')} onClick={onBack}>BACK</button>}>
        <Status tone="trouble">{local.error || 'Your ComfyUI did not answer. Start it, then come back.'}</Status>
      </Frame>
    )
  }
  const nothing = plan.files.length === 0 && plan.packs.length === 0
  if (nothing && plan.refused.length === 0) {
    return (
      <Frame step={step} of={of} eyebrow={LOCAL_EYEBROW} question="Your ComfyUI has everything." version={version}
        footer={<button type="button" style={button('forward')} onClick={onNext}>CONTINUE</button>}>
        <Status tone="ok">{plan.kept > 0 ? `${count(plan.kept, 'file', 'files')} already in place, kept as they are.` : 'Every model and node pack Krea 2 needs is already there.'}</Status>
      </Frame>
    )
  }
  const refused = plan.refused.length > 0
  const reason = refused ? plan.refused[0] : (local.can_fix || action?.disabled_reason || '')
  // A file from Civitai (or a gated Hugging Face file) needs the person's token before anything starts.
  const needs = plan.needs ?? []
  const asked = fields.filter((one) => needs.includes(one.name) || one.name === 'COMFY_MODELS_DIR')
  const missing = needs.filter((name) => (draft[name] ?? '').trim() === '')
  const off = busy || refused || action === undefined || !action.enabled || missing.length > 0
  const dirty = Object.keys(draft).length > 0
  const approve = async (): Promise<void> => {
    if (action === undefined) return
    if (dirty && !(await onSave(draft))) return
    setDraft({})
    onRun(action)
  }
  return (
    <Frame step={step} of={of} eyebrow={LOCAL_EYEBROW} version={version}
      question={`Castmaker will add ${gb(plan.bytes)} to your ComfyUI.`}
      footer={<>
        <button type="button" style={forward(off)} disabled={off} onClick={() => void approve()}>
          {busy ? 'STARTING' : 'APPROVE AND DOWNLOAD'}
        </button>
        <button type="button" style={button('quiet')} onClick={onBack}>CANCEL</button>
      </>}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 34 }}>
        {plan.files.length > 0 && (
          <div>
            <Heading>{count(plan.files.length, 'model file', 'model files')}</Heading>
            {plan.files.map((one) => <FileRow key={one.name} name={one.name} folder={one.folder} right={gb(one.bytes)} />)}
          </div>
        )}
        {plan.packs.length > 0 && (
          <div>
            <Heading>{count(plan.packs.length, 'node pack', 'node packs')}</Heading>
            {plan.packs.map((one) => <FileRow key={one.name} name={one.name} folder={one.folder} right="" />)}
          </div>
        )}
        {plan.packs.length > 0 && (
          <div>
            <Heading>Python packages, in ComfyUI's own Python</Heading>
            {plan.packages === null
              ? <Record rows={[['Added', 'What the node pack lists, if missing']]} />
              : <Record rows={[
                  ['Added', plan.packages.added.length === 0 ? 'None' : <Mono>{plan.packages.added.join(' · ')}</Mono>],
                  ['Kept as they are', plan.packages.kept.length === 0 ? 'None' : <Mono>{plan.packages.kept.join(' · ')}</Mono>],
                ]} />}
          </div>
        )}
        {asked.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
            {missing.length > 0 && (
              <Status tone="attention">
                {missing.includes('CIVITAI_TOKEN') ? 'Some of these files come from Civitai, which asks for your token.' : 'Some of these files ask for your Hugging Face token.'}
              </Status>
            )}
            {asked.map((one) => (
              <Entry key={one.name} label={one.label} placeholder={one.placeholder} secret={one.secret}
                stored={one.state === 'set'} where={one.where} envName={one.name} shadowed={one.shadowed}
                value={draft[one.name] ?? (one.secret ? '' : one.value)}
                onChange={(value) => setDraft((was) => ({ ...was, [one.name]: value }))} />
            ))}
          </div>
        )}
        {reason !== ''
          ? <Status tone="trouble">{reason}</Status>
          : <Status tone="ok">Nothing you already have is replaced. A file with the same name and other contents stays, and setup names it.</Status>}
        {said !== '' && <Status tone="trouble">{said}</Status>}
      </div>
    </Frame>
  )
}

/* ---------------------------------------------- 4 and 5. Download, restart */

interface FileState { name: string, folder: string, bytes: number, done: number }

function readFiles(detail: Record<string, number | string> | undefined): FileState[] {
  try {
    const parsed: unknown = JSON.parse(String(detail?.files ?? '[]'))
    return Array.isArray(parsed) ? parsed as FileState[] : []
  } catch {
    return []
  }
}

const MOMENTS = ['Stopped', 'Back', 'Nodes loaded']
const MOMENT_AT: Record<string, number> = { waiting: 0, stopped: 1, failed: 2, loaded: 3 }

function Moments({ at, failed }: { at: number, failed: boolean }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)' }}>
      {MOMENTS.map((name, index) => {
        const done = index < at
        const here = index === at
        const bad = here && failed
        const colour = bad ? sev.trouble : done || here ? brass : ink(0.2)
        return (
          <div key={name} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center' }}>
              <span style={{
                width: 14, height: 14, borderRadius: 99, flexShrink: 0, boxSizing: 'border-box',
                background: done || bad ? colour : 'transparent', border: `2px solid ${colour}`,
              }} />
              {index < MOMENTS.length - 1 && <span style={{ flex: 1, height: 2, background: done ? brass : ink(0.12) }} />}
            </div>
            <span style={{ font: `${done || here ? 600 : 400} 14px ${type.ui}`, color: ink(done || here ? 0.92 : 0.62) }}>{name}</span>
          </div>
        )
      })}
    </div>
  )
}

export function LocalWorking({ job, version, step, of, fetchReport, onDismiss }: {
  job: JobState
  version: string
  step: number
  of: number
  fetchReport: () => Promise<{ text: string }>
  onDismiss?: () => void
}) {
  const detail = job.detail
  const files = readFiles(detail)
  const phase = String(detail?.phase ?? 'download')
  const moment = String(detail?.moment ?? 'waiting')
  const install = String(detail?.install ?? 'manual')
  const failed = job.state === 'failed'
  const finished = job.state === 'done'

  if (failed) {
    return (
      <Frame step={step} of={of} eyebrow={LOCAL_EYEBROW} question="That did not finish." version={version}
        footer={onDismiss === undefined ? undefined : <button type="button" style={button('forward')} onClick={onDismiss}>BACK TO SETUP</button>}>
        <Trouble said={job.error} fetchReport={fetchReport} />
      </Frame>
    )
  }

  if (finished || phase === 'restart') {
    const at = finished ? 3 : MOMENT_AT[moment] ?? 0
    const broke = !finished && moment === 'failed'
    const question = finished ? 'ComfyUI is back with everything.'
      : broke ? 'ComfyUI is back, but the new nodes did not load.'
      : 'Restart ComfyUI.'
    return (
      <Frame step={step + 1} of={of} eyebrow={LOCAL_EYEBROW} question={question} version={version}
        footer={finished && onDismiss !== undefined
          ? <button type="button" style={button('forward')} onClick={onDismiss}>RENDER THE FIRST FRAME</button>
          : undefined}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 34 }}>
          {!finished && at < 3 && (
            <Record rows={[[INSTALL_NAME[install] ?? 'Your ComfyUI', HOW_TO_RESTART[install] ?? HOW_TO_RESTART.manual]]} />
          )}
          <Moments at={at} failed={broke} />
          {broke && <Status tone="trouble">ComfyUI's console names the error. Castmaker Doctor puts it in the report.</Status>}
          {!finished && <Ticker seconds={job.seconds} />}
        </div>
      </Frame>
    )
  }

  const left = files.reduce((sum, one) => sum + Math.max(0, one.bytes - one.done), 0)
  const mbps = Number(detail?.mbps ?? 0)
  const minutes = mbps > 0 ? Math.max(1, Math.round(left / (mbps * 1e6) / 60)) : 0
  const current = files.find((one) => one.done > 0 && one.done < one.bytes) ?? files.find((one) => one.done < one.bytes)
  return (
    <Frame step={step} of={of} eyebrow={LOCAL_EYEBROW} question="Downloading the models." version={version}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 34 }}>
        <Installing step={current === undefined ? job.step : current.name} done={0} total={0} seconds={job.seconds}
          budget={job.budget} note="Stopping keeps what has already arrived." detail={detail} />
        {files.length > 0 && (
          <div>
            <Heading>{left === 0 ? 'Checking the files' : minutes > 0 ? `About ${count(minutes, 'minute', 'minutes')} left` : 'Starting'}</Heading>
            {files.map((one) => {
              const share = one.bytes > 0 ? Math.floor((one.done / one.bytes) * 100) : 0
              const right = one.done >= one.bytes ? 'done'
                : one.done > 0 ? <b style={{ color: brass, fontWeight: 600 }}>{share}%</b>
                : 'next'
              return <FileRow key={one.name} name={one.name} folder={one.folder} right={right} />
            })}
          </div>
        )}
      </div>
    </Frame>
  )
}
