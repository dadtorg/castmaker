import type { Card } from './cards.ts'
import type { Action, Check, Ladder, PodState } from './wire.ts'

export interface Line {
  id: string
  label: string
  value: string
  change: number
  check: () => Promise<Check[]>
}

export function checkRow(id: string, label: string, severity: Check['severity'], value: string): Check {
  return { id, label, severity, value, fix: '', detail: '' }
}

export function connectionLines(ladder: Ladder, cards: Card[], machine: PodState | null, ask: {
  preflight: (what: string) => Promise<Check[]>
  probe: (action: Action) => Promise<Record<string, unknown> | undefined>
}): Line[] {
  const at = (id: string) => cards.findIndex((one) => one.id === id)
  const stage = (id: string) => ladder.stages.find((one) => one.id === id)
  const renderer = stage('renderer')
  const rented = renderer?.mode === 'rented'
  const probed = async (stageId: string, actionId: string, label: string, passed: string): Promise<Check[]> => {
    const action = stage(stageId)?.actions.find((one) => one.id === actionId)
    if (action === undefined) return [checkRow(actionId, label, 'warn', 'This cannot be tested from here.')]
    const answer = await ask.probe(action)
    const error = answer?.['error']
    return answer?.['ok'] === false
      ? [checkRow(actionId, label, 'fail', typeof error === 'string' && error !== '' ? error : 'It did not answer.')]
      : [checkRow(actionId, label, 'ok', passed)]
  }
  const lines: Line[] = []
  if (stage('writer') !== undefined) {
    lines.push({
      id: 'writer', label: 'Writer', change: at('writer.key'),
      value: ladder.writer_tested === true ? 'OpenRouter. It answered its test.' : 'OpenRouter. Not tested yet.',
      check: () => probed('writer', 'probe_writer', 'The writer', 'The writer answered its test.'),
    })
  }
  if (renderer !== undefined) {
    const url = renderer.fields.find((one) => one.name === 'COMFY_URL')?.value ?? ''
    lines.push({
      id: 'renderer', label: 'Renderer', change: at('renderer.choose'),
      value: rented ? 'RunPod. Castmaker starts the machine when you render.' : url !== '' ? `Your ComfyUI at ${url}.` : 'Your ComfyUI.',
      check: () => rented ? ask.preflight('machine')
        : probed('renderer', 'probe_renderer', 'Your ComfyUI', 'Your ComfyUI answered.'),
    })
  }
  if (rented) {
    const disk = machine?.volume ?? null
    const size = typeof disk?.size_gb === 'number' ? `${disk.size_gb} GB` : ''
    const month = typeof disk?.monthly_usd === 'number' ? `$${disk.monthly_usd.toFixed(2)} a month` : ''
    lines.push({
      id: 'disk', label: 'Disk', change: at('renderer.setup'),
      value: disk === null ? 'Ready.' : [size, disk.data_center, month].filter((one) => one !== '').join(' · '),
      check: () => ask.preflight('disk'),
    })
    lines.push({
      id: 'keys', label: 'Keys', change: at('renderer.civitai'),
      value: 'RunPod and Civitai.',
      check: async () => [...await ask.preflight('runpod'), ...await ask.preflight('downloads')],
    })
  }
  return lines
}
