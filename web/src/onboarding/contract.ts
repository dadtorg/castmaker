                                                             
export type ComponentId = 'runtime' | 'renderer' | 'writer'
export type Stage = 'setup' | 'rendering' | 'rpg' | 'studio'
export type Status = 'unconfigured' | 'checking' | 'ready' | 'unavailable' | 'needs_attention'
export type Component = {
  id: ComponentId
  label: string
  status: Status
  code: string
  message: string
  checked_at: string | null
  last_success_at: string | null
  retryable: boolean
  action: string
}
export type Configuration = {
  comfy_url: string
  comfy_token_set: boolean
  deepinfra_api_key_set: boolean
  deepinfra_model: string
}
export type Snapshot = {
  revision: number
  configuration_revision: number
  checked_at: string | null
  renderer_mode: '' | 'local' | 'runpod'
  components: Component[]
  configuration: Configuration
  available_models: string[]
  stage: Stage
  module: { id: string; status: string; code: string; message: string; installed?: boolean }
  issues: { code: string; message: string; action: string }[]
}
export type Changes = Partial<Configuration> & {
  expected_revision?: number
  renderer_mode?: 'local' | 'runpod'
  comfy_token?: string
  deepinfra_api_key?: string
}
export type View = {
  snapshot: Snapshot | null
  connected: boolean
  busy: boolean
  error: string
  retryAt: number | null
}

export function isSnapshot(value: unknown): value is Snapshot {
  if (!value || typeof value !== 'object') return false
  const v = value as Partial<Snapshot>
  return Number.isInteger(v.revision) && (v.revision ?? -1) >= 0 && Array.isArray(v.components)
    && Number.isInteger(v.configuration_revision) && (v.configuration_revision ?? -1) >= 0
    && v.components.length === 3
    && v.components.every(c => c && typeof c === 'object'
      && ['unconfigured', 'checking', 'ready', 'unavailable', 'needs_attention'].includes(c.status)
      && typeof c.message === 'string' && typeof c.retryable === 'boolean'
      && typeof c.label === 'string' && typeof c.code === 'string' && typeof c.action === 'string'
      && (c.checked_at === null || typeof c.checked_at === 'string')
      && (c.last_success_at === null || typeof c.last_success_at === 'string'))
    && ['runtime', 'renderer', 'writer'].every(id => v.components!.some(c => c.id === id))
    && !!v.configuration && typeof v.configuration.comfy_url === 'string'
    && typeof v.configuration.comfy_token_set === 'boolean'
    && typeof v.configuration.deepinfra_api_key_set === 'boolean'
    && typeof v.configuration.deepinfra_model === 'string'
    && ['', 'local', 'runpod'].includes(v.renderer_mode ?? 'invalid')
    && Array.isArray(v.available_models) && v.available_models.every(id => typeof id === 'string')
    && !!v.module && v.module.id === 'rpg'
    && ['unconfigured', 'checking', 'ready', 'unavailable', 'needs_attention'].includes(v.module.status)
    && typeof v.module.message === 'string' && typeof v.module.code === 'string'
    && (v.module.installed === undefined || typeof v.module.installed === 'boolean')
    && Array.isArray(v.issues) && v.issues.every(issue => issue && typeof issue === 'object'
      && typeof issue.code === 'string' && typeof issue.message === 'string' && typeof issue.action === 'string')
    && ['setup', 'rendering', 'rpg', 'studio'].includes(v.stage ?? '')
}

export function component(snapshot: Snapshot | null, id: ComponentId): Component | undefined {
  return snapshot?.components.find(value => value.id === id)
}

export function stageAvailable(snapshot: Snapshot | null, stage: Stage): boolean {
  if (stage === 'setup') return true
  if (component(snapshot, 'runtime')?.status !== 'ready') return false
  if (stage === 'rendering') return true
  if (component(snapshot, 'renderer')?.status !== 'ready') return false
  if (stage === 'rpg') return true
  return snapshot?.stage === 'studio'
    && snapshot.components.every(value => value.status === 'ready')
    && snapshot.module.status === 'ready'
}
