                                                                          
export type Page = 'characters' | 'scenes' | 'gallery'
export type JobState = 'queued' | 'running' | 'done' | 'error'
export interface Job {
  id: string; lane: string; kind: string; state: JobState; label: string
  error: string | null; target_type: string; target_id: string
  scene_id?: string | null; card_id?: string | null; finished_at?: string | null
}
export interface Render {
  id: string; file_path: string; width: number; height: number; seed: number
  revision: number; starred?: number; media_url?: string; thumbnail_url?: string
}
export interface Outfit {
  id: string; card_id: string; name: string; brief: string; rev: number
  current_render?: Render | null; active_job?: Job | null
}
export interface Card {
  id: string; category: string; name: string; brief: string; age: number | null
  char_class?: string; rev: number; age_ok: boolean; gate_message?: string | null
  current_render?: Render | null; active_job?: Job | null; outfits?: Outfit[]
  outfit_count?: number
}
export interface CastMember { card_id: string; outfit_id: string | null }
export interface SceneImage {
  id: string; position: number; beat: string; state: string
  current_render: Render | null; active_job?: Job | null
}
export interface Scene {
  id: string; title: string; brief: string; direction: string; rev: number
  target_count: number; aspect_ratio: string; cast: CastMember[]; images: SceneImage[]
  gate?: boolean; gate_message?: string | null; cover?: Render | null
  image_count?: number; rendered_count?: number
}
export interface GalleryItem {
  image_id: string; position: number; beat: string; current: Render; revisions: Render[]
}
export interface GalleryGroup { scene_id: string; title: string; items: GalleryItem[] }
export interface Catalogue { cards: Card[]; scenes: Scene[]; groups: GalleryGroup[]; jobs: Job[] }
export interface StudioView extends Catalogue {
  loaded: boolean; connected: boolean; working: boolean; error: string
  notice: string; revision: number
}
export interface CharacterDraft { name: string; age: string; brief: string }
export interface SceneDraft { title: string; brief: string; target_count: number; aspect_ratio: string }

export function active(job: Pick<Job, 'state'>): boolean {
  return job.state === 'queued' || job.state === 'running'
}

export function characterBody(draft: CharacterDraft): { name: string; age: number; brief: string } {
  const age = Number(draft.age)
  if (!draft.name.trim()) throw new Error('Give your character a name.')
  if (!draft.age.trim() || !Number.isInteger(age) || age < 21) throw new Error('Enter an exact character age of 21 or older.')
  return { name: draft.name.trim(), age, brief: draft.brief.trim() }
}

export function sceneBody(draft: SceneDraft): SceneDraft {
  if (!draft.title.trim()) throw new Error('Give your scene a title.')
  if (!Number.isInteger(draft.target_count) || draft.target_count < 1 || draft.target_count > 64)
    throw new Error('Choose between 1 and 64 images.')
  return { ...draft, title: draft.title.trim(), brief: draft.brief.trim() }
}

export function safeMediaPath(render: Render, thumbnail = false): string {
  const supplied = thumbnail ? render.thumbnail_url : render.media_url
  if (supplied) {
    try {
      const decoded = decodeURIComponent(supplied)
      if (/^\/api\/studio\/media\//.test(decoded) && !/[\\?#\u0000-\u001f]/.test(decoded)
        && !decoded.split('/').some(part => part === '..' || part === '.')) return supplied
    } catch {                                                                       }
  }
  const pieces = render.file_path.split('/')
  if (!render.file_path || render.file_path.startsWith('/') || /[\\\u0000-\u001f]/.test(render.file_path)
    || pieces.some(part => !part || part === '.' || part === '..')) return ''
  return `/api/studio/media/${thumbnail ? 'thumb/tile/' : ''}${pieces.map(encodeURIComponent).join('/')}`
}
