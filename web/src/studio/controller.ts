                                                                                
import { StudioClient, StudioError } from './api.ts'
import { active, type StudioView } from './types.ts'

export type Outcome<T> = { ok: true; value: T } | { ok: false; uncertain: boolean; conflict: boolean }
export class StudioController {
  readonly client: StudioClient
  private readonly notify: (value: StudioView) => void
  private state: StudioView = { cards: [], scenes: [], groups: [], jobs: [], loaded: false,
    connected: false, working: false, error: '', notice: '', revision: 0 }
  private stopped = true
  private timer: ReturnType<typeof setTimeout> | undefined
  private generation = 0
  private request = 0
  private reads = new AbortController()
  private refreshPromise: Promise<void> | null = null
  private catalogueUntil = 0
  private readonly now: () => number
  constructor(notify: (value: StudioView) => void, client = new StudioClient(), now: () => number = Date.now) {
    this.notify = notify; this.client = client; this.now = now
  }
  private emit(change: Partial<StudioView>) {
    this.state = { ...this.state, ...change }
    if (!this.stopped) this.notify({ ...this.state })
  }
  start() { if (!this.stopped) return; this.stopped = false; this.reads = new AbortController(); void this.tick(true) }
  stop() {
    this.stopped = true; this.generation++; this.request++; clearTimeout(this.timer)
    this.reads.abort(); this.refreshPromise = null
  }
  refresh(): Promise<void> {
    if (this.stopped) return Promise.resolve()
    if (this.refreshPromise) return this.refreshPromise
    const generation = this.generation, request = ++this.request
    const pending = this.client.catalogue(this.reads.signal).then(data => {
      if (this.stopped || generation !== this.generation || request !== this.request) return
      this.catalogueUntil = this.now() + 60000
      this.emit({ ...data, loaded: true, connected: true, error: '', revision: this.state.revision + 1 })
    }).catch(error => {
      if (this.stopped || generation !== this.generation || request !== this.request) return
      this.emit({ connected: false, error: error instanceof Error ? error.message : 'The studio could not reconnect.' })
    }).finally(() => { if (this.refreshPromise === pending) this.refreshPromise = null })
    this.refreshPromise = pending
    return pending
  }
  private async tick(initial = false) {
    const generation = this.generation
    let request = this.request
    try {
      if (initial || !this.state.loaded || !this.state.connected || this.now() >= this.catalogueUntil && !this.state.working) await this.refresh()
      else if (!this.state.working) {
        request = ++this.request
        const jobs = await this.client.jobs(this.reads.signal)
        if (this.stopped || generation !== this.generation || request !== this.request) return
        const changed = JSON.stringify(jobs) !== JSON.stringify(this.state.jobs)
        this.emit({ jobs, connected: true })
        if (changed) await this.refresh()
      }
    } catch (error) {
      if (!this.stopped && generation === this.generation && request === this.request)
        this.emit({ connected: false, error: error instanceof Error ? error.message : 'The studio could not reconnect.' })
    } finally {
      if (!this.stopped && generation === this.generation) {
        clearTimeout(this.timer)
        this.timer = setTimeout(() => void this.tick(), this.state.jobs.some(active) ? 2500 : 10000)
      }
    }
  }
  async act<T>(label: string, action: (client: StudioClient) => Promise<T>): Promise<Outcome<T>> {
    if (this.state.working || this.stopped) return { ok: false, uncertain: false, conflict: false }
    const generation = this.generation
    this.request++
    this.emit({ working: true, error: '', notice: '' })
    try {
      const value = await action(this.client)
      if (!this.stopped && generation === this.generation) {
        await this.refreshPromise
        await this.refresh()
        this.emit({ notice: label })
      }
      return { ok: true, value }
    } catch (error) {
      const conflict = error instanceof StudioError && error.conflict
      const uncertain = error instanceof StudioError && error.uncertain
      if (!this.stopped && generation === this.generation) {
        await this.refreshPromise
        await this.refresh()
        this.emit({ error: error instanceof Error ? error.message : 'The action did not complete.',
          notice: conflict ? 'Your edits are still in the form. Reload the saved version before trying again.'
            : uncertain ? 'Check the library and job list before repeating this action.' : '' })
      }
      return { ok: false, uncertain, conflict }
    } finally {
      if (!this.stopped && generation === this.generation) this.emit({ working: false })
    }
  }
}
