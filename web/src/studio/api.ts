                                                                                
import type { Card, Catalogue, CastMember, GalleryGroup, Job, Outfit, Scene } from './types.ts'

export class StudioError extends Error {
  readonly status: number
  readonly uncertain: boolean
  readonly conflict: boolean
  constructor(message: string, status = 0, uncertain = false, conflict = false) {
    super(message); this.status = status; this.uncertain = uncertain; this.conflict = conflict
  }
}
export type Sender = (input: string, init: RequestInit) => Promise<Response>
const BASE = '/api/studio'
const id = (value: string) => encodeURIComponent(value)

function errorMessage(value: unknown): string {
  if (!value || typeof value !== 'object') return 'The request could not be completed.'
  const body = value as { error?: { message?: unknown }; detail?: unknown }
  if (typeof body.error?.message === 'string') return body.error.message
  if (typeof body.detail === 'string') return body.detail
  if (Array.isArray(body.detail)) {
    const first = body.detail[0] as { loc?: unknown[]; msg?: unknown } | undefined
    if (typeof first?.msg === 'string') return `${first.loc?.at(-1) ?? 'Input'}: ${first.msg}`
  }
  return 'The request could not be completed.'
}

function revisionConflict(value: unknown, status: number): boolean {
  if (status !== 409 || !value || typeof value !== 'object') return false
  const error = (value as { error?: { code?: unknown; detail?: { server?: unknown } } }).error
  return error?.code === 'conflict' && !!error.detail?.server && typeof error.detail.server === 'object'
}

export class StudioClient {
  private readonly sender: Sender
  private running = 0
  private queue: Array<() => void> = []
  constructor(sender: Sender = (input, init) => fetch(input, init)) { this.sender = sender }

  async request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
    if (!path.startsWith('/') || path.startsWith('//') || path.includes('://')) throw new Error('Invalid catalogue path.')
    const reading = method === 'GET'
    if (reading) {
      await new Promise<void>(resolve => {
        const enter = () => { this.running++; resolve() }
        if (this.running < 4) enter(); else this.queue.push(enter)
      })
    }
    const controller = reading ? new AbortController() : undefined
    const abort = () => controller?.abort()
    signal?.addEventListener('abort', abort, { once: true })
    if (signal?.aborted) abort()
    const timeout = controller ? setTimeout(() => controller.abort(), 20000) : undefined
    try {
      if (controller?.signal.aborted) throw new DOMException('Read cancelled', 'AbortError')
      const response = await this.sender(`${BASE}${path}`, {
        method, headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body), signal: controller?.signal,
      })
      let value: unknown
      try { value = await response.json() }
      catch { throw new StudioError('The reply was incomplete. Refresh the library to check the outcome.', response.status, !reading) }
      if (!response.ok) throw new StudioError(errorMessage(value), response.status,
        !reading && (response.status >= 500 || response.status === 408), revisionConflict(value, response.status))
      return value as T
    } catch (error) {
      if (error instanceof StudioError) throw error
      if (reading && signal?.aborted) throw new DOMException('Read cancelled', 'AbortError')
      throw new StudioError(reading ? 'The studio connection was interrupted. Your library is still saved.'
        : 'The reply was interrupted. The action may have completed; refresh before trying it again.', 0, !reading)
    } finally {
      clearTimeout(timeout); signal?.removeEventListener('abort', abort)
      if (reading) { this.running--; this.queue.shift()?.() }
    }
  }

  async catalogue(signal?: AbortSignal): Promise<Catalogue> {
    const [cards, scenes, gallery, jobs] = await Promise.all([
      this.request<{ cards: Card[] }>('GET', '/cards?category=rpg', undefined, signal),
      this.scenes(signal),
      this.request<{ groups: GalleryGroup[] }>('GET', '/gallery?category=rpg', undefined, signal),
      this.request<{ jobs: Job[] }>('GET', '/jobs?active=1', undefined, signal),
    ])
    if (!Array.isArray(cards.cards) || !Array.isArray(scenes)
      || !Array.isArray(gallery.groups) || !Array.isArray(jobs.jobs)) throw new StudioError('The studio returned an incomplete catalogue. Try reconnecting.')
    return { cards: cards.cards, scenes, groups: gallery.groups, jobs: jobs.jobs }
  }
  private async scenes(signal?: AbortSignal): Promise<Scene[]> {
    const scenes: Scene[] = [], cursors = new Set<string>()
    let cursor = ''
    do {
      const page = await this.request<{ scenes: Scene[]; next_cursor?: string | null }>('GET',
        `/scenes?category=rpg&summary=true&limit=200${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`, undefined, signal)
      if (!Array.isArray(page.scenes) || page.next_cursor != null && typeof page.next_cursor !== 'string')
        throw new StudioError('The scene list was incomplete. Try reconnecting.')
      scenes.push(...page.scenes)
      cursor = page.next_cursor ?? ''
      if (cursor && cursors.has(cursor)) throw new StudioError('The scene list could not advance. Try reconnecting.')
      cursors.add(cursor)
    } while (cursor)
    return scenes
  }
  async jobs(signal?: AbortSignal): Promise<Job[]> {
    const value = await this.request<{ jobs: Job[] }>('GET', '/jobs?active=1', undefined, signal)
    if (!Array.isArray(value.jobs)) throw new StudioError('The job status could not be read. Try reconnecting.')
    return value.jobs
  }
  card(value: string, signal?: AbortSignal) { return this.request<Card>('GET', `/cards/${id(value)}`, undefined, signal) }
  scene(value: string, signal?: AbortSignal) { return this.request<Scene>('GET', `/scenes/${id(value)}`, undefined, signal) }
  createCard(body: object) { return this.request<Card>('POST', '/cards', { ...body, category: 'rpg' }) }
  updateCard(value: string, rev: number, body: object) { return this.request<Card>('PATCH', `/cards/${id(value)}`, { ...body, base_rev: rev }) }
  produceCard(value: string) { return this.request('POST', `/cards/${id(value)}/produce`, {}) }
  createOutfit(value: string, body: object) { return this.request<Outfit>('POST', `/cards/${id(value)}/outfits`, body) }
  updateOutfit(value: string, rev: number, body: object) { return this.request<Outfit>('PATCH', `/outfits/${id(value)}`, { ...body, base_rev: rev }) }
  produceOutfit(value: string) { return this.request('POST', `/outfits/${id(value)}/produce`, {}) }
  createScene(body: object) { return this.request<Scene>('POST', '/scenes', { ...body, category: 'rpg' }) }
  updateScene(value: string, rev: number, body: object) { return this.request<Scene>('PATCH', `/scenes/${id(value)}`, { ...body, base_rev: rev }) }
  setCast(value: string, rev: number, cast: CastMember[]) { return this.request<Scene>('PUT', `/scenes/${id(value)}/cast`, { base_rev: rev, cast }) }
  produceScene(value: string) { return this.request('POST', `/scenes/${id(value)}/produce`, {}) }
  stopScene(value: string) { return this.request<{ cancelled: number; scene: Scene; cascade: string }>('POST', `/scenes/${id(value)}/stop`, {}) }
  retryJob(value: string) { return this.request('POST', `/jobs/${id(value)}/retry`, {}) }
}
