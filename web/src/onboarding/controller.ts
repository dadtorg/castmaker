                                                                                 
import { isSnapshot, type Changes, type ComponentId, type Snapshot, type View } from './contract.ts'
import { en } from './en.ts'

export type Transport = (path: string, body?: object) => Promise<unknown>
export const POLL_MS = 5000
export const CHECK_MS = 60000
export const MAX_BACKOFF_MS = 30000
export const MODULE_INSTALL_PATH = '/api/modules/rpg/install'

export async function request(path: string, body?: object): Promise<unknown> {
  const abort = new AbortController()
  const timeout = setTimeout(() => abort.abort(), 25000)
  try {
    const response = await fetch(path === MODULE_INSTALL_PATH ? path : `/api/readiness${path}`, {
      method: body ? 'POST' : 'GET', signal: abort.signal,
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined,
    })
    let result: unknown
    try { result = await response.json() } catch { throw new Error(en.unreadable) }
    if (!response.ok) {
      const error = result as { error?: { message?: string } }
      throw new Error(error.error?.message || en.requestFailed)
    }
    return result
  } catch (error) {
    if (abort.signal.aborted) throw new Error(en.timeout)
    throw error
  } finally { clearTimeout(timeout) }
}

export class ReadinessController {
  private readonly notify: (view: View) => void
  private readonly transport: Transport
  private readonly now: () => number
  private timer: ReturnType<typeof setTimeout> | undefined
  private stopped = true
  private failures = 0
  private nextCheck = 0
  private generation = 0
  private requestId = 0
  private polling: number | null = null
  private view: View = { snapshot: null, connected: false, busy: false, error: '', retryAt: null }

  constructor(notify: (view: View) => void,
    transport: Transport = request, now: () => number = Date.now) {
    this.notify = notify
    this.transport = transport
    this.now = now
  }

  start(): void {
    if (!this.stopped) return
    this.stopped = false
    void this.poll()
  }

  stop(): void {
    this.stopped = true
    this.generation++
    clearTimeout(this.timer)
  }

  private emit(changes: Partial<View>): void {
    this.view = { ...this.view, ...changes }
    if (!this.stopped) this.notify({ ...this.view })
  }

  private accept(value: unknown): Snapshot {
    if (!isSnapshot(value)) throw new Error(en.unreadable)
                                                                                     
    this.emit({ snapshot: value, connected: true, error: '', retryAt: null })
    return value
  }

  async refresh(): Promise<void> {
    clearTimeout(this.timer)
    this.nextCheck = 0
    await this.poll()
  }

  private async poll(): Promise<void> {
    if (this.stopped || this.polling === this.generation) return
    const generation = this.generation
    this.polling = generation
    let requestId = this.requestId
    try {
      if (this.view.busy) return
      requestId = ++this.requestId
      const value = await this.transport('')
      if (this.stopped || generation !== this.generation || requestId !== this.requestId) return
      const snapshot = this.accept(value)
      this.failures = 0
      if (!this.view.busy && this.now() >= this.nextCheck
        && snapshot.components.some(c => c.status !== 'checking')) {
        this.nextCheck = this.now() + CHECK_MS
        await this.check('all')
      }
    } catch {
      if (this.stopped || generation !== this.generation || requestId !== this.requestId) return
      this.failures++
      this.emit({ connected: false, error: en.reconnectDetail })
    } finally {
      if (this.polling === generation) this.polling = null
      if (!this.stopped && generation === this.generation) {
        const delay = Math.min(MAX_BACKOFF_MS, POLL_MS * 2 ** Math.min(this.failures, 3))
        this.emit({ retryAt: this.failures ? this.now() + delay : null })
        clearTimeout(this.timer)
        this.timer = setTimeout(() => void this.poll(), delay)
      }
    }
  }

  async check(id: ComponentId | 'all'): Promise<void> {
    if (this.view.busy || this.stopped) return
    const generation = this.generation
    ++this.requestId
    this.emit({ busy: true, error: '' })
    try {
      const value = await this.transport('/check', { component: id })
      if (!this.stopped && generation === this.generation) this.accept(value)
    } catch (error) {
      if (!this.stopped && generation === this.generation) {
        this.emit({ connected: false, error: error instanceof Error ? error.message : en.requestFailed })
      }
    } finally {
      if (!this.stopped && generation === this.generation) {
        this.nextCheck = this.now() + CHECK_MS
        this.emit({ busy: false })
      }
    }
  }

  async configure(changes: Changes, id: ComponentId): Promise<boolean> {
    if (this.view.busy || this.stopped) return false
    const generation = this.generation
    ++this.requestId
    this.emit({ busy: true, error: '' })
    try {
      const value = await this.transport('/configure', changes)
      if (this.stopped || generation !== this.generation) return false
      this.accept(value)
      this.emit({ busy: false })
      await this.check(id)
      return true
    } catch (error) {
      if (!this.stopped && generation === this.generation) {
        this.emit({ error: error instanceof Error ? error.message : en.settingsError })
      }
      return false
    } finally {
      if (!this.stopped && generation === this.generation) this.emit({ busy: false })
    }
  }

  async installRpg(): Promise<boolean> {
    if (this.view.busy || this.stopped) return false
    const generation = this.generation
    ++this.requestId
    this.emit({ busy: true, error: '' })
    try {
      const value = await this.transport(MODULE_INSTALL_PATH, {})
      if (this.stopped || generation !== this.generation) return false
      this.accept(value)
      return true
    } catch (error) {
      if (!this.stopped && generation === this.generation) {
        this.emit({ error: `${error instanceof Error ? error.message : en.installError} ${en.installOutcome}` })
      }
      return false
    } finally {
      if (!this.stopped && generation === this.generation) this.emit({ busy: false })
    }
  }
}
