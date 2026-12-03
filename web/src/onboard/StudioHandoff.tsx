import { useState } from 'react'
import { button, ink, type } from './look.ts'

async function post(path: string, body: object = {}) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), 25000)
  try {
    const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: controller.signal, redirect: 'error' })
    const value = await response.json()
    if (!response.ok) throw new Error(value.error?.message || value.detail || 'Setup needs attention. Your work is saved.')
    return value
  } finally { clearTimeout(timer) }
}

const FRESH_START_KEYS = ['castden.pages', 'castden.first_use_notice.accepted', 'castden.first_steps']
const FINISHED_KEY = 'castden.finished_setup'

export function freshStudioStart(mark: string) {
  try {
    if (localStorage.getItem(FINISHED_KEY) === mark) return
    for (const key of FRESH_START_KEYS) localStorage.removeItem(key)
    localStorage.setItem(FINISHED_KEY, mark)
  } catch {}
}

export function useOpenStudio(onStudio?: () => void, before?: () => void) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function open() {
    setBusy(true); setError('')
    try { await post('/api/setup/studio'); before?.(); onStudio?.() }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Studio could not finish opening. Retry to resume.') }
    finally { setBusy(false) }
  }
  return { busy, error, open }
}

export function StudioHandoff({ onStudio }: { onStudio?: () => void }) {
  const { busy, error, open } = useOpenStudio(onStudio)
  return <aside aria-label="Studio" style={{ padding: '16px 28px', borderBottom: `1px solid ${ink(.15)}`, font: `13px ${type.ui}`, display: 'flex', alignItems: 'center', gap: 18, flexWrap: 'wrap' }}>
    <span>Your library is available while you prepare connections.</span>
    <button type="button" style={button('forward')} disabled={busy || !onStudio} onClick={() => void open()}>{busy ? 'PREPARING STUDIO…' : 'OPEN STUDIO'}</button>
    {error && <span role="alert">{error}</span>}
  </aside>
}

export function LocalPreparation({ onNext, onBack }: { onNext: () => void; onBack: () => void }) {
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  async function receive(file: File | undefined) {
    if (!file) return
    if (file.size > 2_000_000) { setMessage('Choose a helper report smaller than 2 MB.'); return }
    setBusy(true)
    try {
      const report = JSON.parse(await file.text())
      const value = await post('/api/setup/comfy-report', { report })
      setMessage(value.message)
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : 'That report could not be read.'); }
    finally { setBusy(false) }
  }
  return <main style={{ maxWidth: 720, margin: '64px auto', padding: 28, font: `16px/1.7 ${type.ui}` }}>
    <h1>Prepare your ComfyUI computer</h1>
    <p>On a Mac, automatic preparation is not available. Install ComfyUI yourself, then continue to its address.</p>
    <p>Run the Castmaker helper on the computer that runs ComfyUI. It checks this RPG release, shows required repairs, and verifies the running renderer after installation.</p>
    <p><a href="/api/setup/comfy-helper" download>Download the ComfyUI helper</a></p>
    <p>Run the downloaded Python helper with --help for commands. Start with audit, review the saved repair plan, then apply using its approval digest.</p>
    <p><code>python castden-comfy-setup.pyz --help</code></p>
    <label>Import its verification report <input type="file" accept="application/json,.json" disabled={busy} onChange={event => void receive(event.target.files?.[0])} /></label>
    {message && <p role="status">{message}</p>}
    <p>If ComfyUI is already prepared, continue to its connection address. Castmaker verifies that connection before generation.</p>
    <div style={{ display: 'flex', gap: 16 }}><button type="button" style={button('forward')} onClick={onBack}>BACK</button><button type="button" style={button('forward')} onClick={onNext}>CONTINUE TO CONNECTION</button></div>
  </main>
}
