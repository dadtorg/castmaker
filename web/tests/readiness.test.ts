                                                                             
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { MODULE_INSTALL_PATH, ReadinessController } from '../src/onboarding/controller.ts'
import { isSnapshot, stageAvailable, type Snapshot, type View } from '../src/onboarding/contract.ts'

function snapshot(revision = 1): Snapshot {
  return { revision, configuration_revision: 1, checked_at: null, renderer_mode: 'local', stage: 'rpg',
    configuration: { comfy_url: 'http://127.0.0.1:8188', comfy_token_set: false,
      deepinfra_api_key_set: false, deepinfra_model: '' }, available_models: [], issues: [],
    module: { id: 'rpg', status: 'unavailable', code: 'unverified', message: 'Not installed.' },
    components: (['runtime', 'renderer', 'writer'] as const).map(id => ({ id, label: id,
      status: 'ready', code: 'connected', message: 'Connected.', action: 'check', retryable: true,
      checked_at: null, last_success_at: null })) }
}
async function settle() { for (let count = 0; count < 20; count++) await Promise.resolve() }

test('studio requires verified components and a verified module', () => {
  const value = snapshot()
  assert.equal(stageAvailable(value, 'studio'), false)
  value.stage = 'studio'; value.module.status = 'ready'
  assert.equal(stageAvailable(value, 'studio'), true)
  value.components[1]!.status = 'unavailable'
  assert.equal(stageAvailable(value, 'studio'), false)
})

test('malformed component states cannot be displayed as readiness', () => {
  assert.equal(isSnapshot(snapshot()), true)
  assert.equal(isSnapshot({ ...snapshot(), components: [null, null, null] }), false)
  assert.equal(isSnapshot({ ...snapshot(), components: [] }), false)
  assert.equal(isSnapshot({ ...snapshot(), revision: -1 }), false)
  assert.equal(isSnapshot({ ...snapshot(), issues: [null] }), false)
  assert.equal(isSnapshot({ ...snapshot(), configuration: { comfy_url: '' } }), false)
  assert.equal(isSnapshot({ ...snapshot(), module: { status: 'ready' } }), false)
  assert.equal(isSnapshot({ ...snapshot(), module: { ...snapshot().module, installed: true } }), true)
  assert.equal(isSnapshot({ ...snapshot(), module: { ...snapshot().module, installed: false } }), true)
  assert.equal(isSnapshot({ ...snapshot(), module: { ...snapshot().module, installed: 'true' } }), false)
  assert.equal(isSnapshot({ ...snapshot(), module: { ...snapshot().module, installed: null } }), false)
})

test('a failed read reschedules itself and reconnects', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let reads = 0
  const views: View[] = []
  const controller = new ReadinessController(view => views.push(view), async path => {
    if (path === '' && ++reads === 1) throw new Error('offline')
    return snapshot()
  })
  t.after(() => controller.stop())
  controller.start(); await settle()
  assert.equal(views.at(-1)?.connected, false)
  t.mock.timers.tick(10000); await settle()
  assert.equal(views.at(-1)?.connected, true)
  assert.equal(reads, 2)
})

test('disconnect preserves the last observation and blocks connection certainty', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let online = true
  const views: View[] = []
  const controller = new ReadinessController(view => views.push(view), async () => {
    if (!online) throw new Error('offline')
    return snapshot()
  })
  t.after(() => controller.stop())
  controller.start(); await settle(); online = false
  t.mock.timers.tick(5000); await settle()
  assert.equal(views.at(-1)?.connected, false)
  assert.equal(views.at(-1)?.snapshot?.configuration.comfy_url, 'http://127.0.0.1:8188')
})

test('a failed configuration mutation is never retried by polling', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let writes = 0
  const controller = new ReadinessController(() => {}, async path => {
    if (path === '/configure') { writes++; throw new Error('save failed') }
    return snapshot()
  })
  t.after(() => controller.stop())
  controller.start(); await settle()
  assert.equal(await controller.configure({ comfy_url: 'http://127.0.0.1:8189' }, 'renderer'), false)
  t.mock.timers.tick(30000); await settle()
  assert.equal(writes, 1)
})

test('stopping the controller prevents late responses and further polling', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let complete: ((value: Snapshot) => void) | undefined
  let notifications = 0
  const controller = new ReadinessController(() => notifications++, () => new Promise(resolve => { complete = resolve }))
  controller.start(); controller.stop(); complete!(snapshot()); await settle()
  t.mock.timers.tick(60000); await settle()
  assert.equal(notifications, 0)
})

test('damaged progress replaces stale success and can recover to a new revision', async t => {
  const views: View[] = []
  let value = snapshot(50)
  const controller = new ReadinessController(view => views.push(view), async () => value)
  t.after(() => controller.stop())
  controller.start(); await settle()
  value = snapshot(0); value.issues = [{ code: 'damaged', message: 'Reconnect', action: 'check' }]
  await controller.refresh()
  assert.equal(views.at(-1)?.snapshot?.issues.length, 1)
  value = snapshot(2); await controller.refresh()
  assert.equal(views.at(-1)?.snapshot?.revision, 2)
  assert.equal(views.at(-1)?.snapshot?.issues.length, 0)
})

test('a reset with no warning replaces a previous successful observation', async t => {
  let value = snapshot(100)
  const views: View[] = []
  const controller = new ReadinessController(view => views.push(view), async () => value)
  t.after(() => controller.stop())
  controller.start(); await settle()
  value = snapshot(0); value.components[1]!.status = 'unconfigured'
  await controller.refresh()
  assert.equal(views.at(-1)?.snapshot?.revision, 0)
  assert.equal(views.at(-1)?.snapshot?.components[1]?.status, 'unconfigured')
})

test('failed checks immediately revoke connection certainty', async t => {
  let fail = false
  const views: View[] = []
  const controller = new ReadinessController(view => views.push(view), async path => {
    if (fail && path === '/check') throw new Error('offline')
    return snapshot()
  })
  t.after(() => controller.stop())
  controller.start(); await settle(); fail = true
  await controller.check('renderer')
  assert.equal(views.at(-1)?.connected, false)
})

test('a delayed read cannot overwrite a newer configuration response', async t => {
  let delay = false
  let complete: ((value: Snapshot) => void) | undefined
  const views: View[] = []
  const controller = new ReadinessController(view => views.push(view), async path => {
    if (delay && path === '') return new Promise(resolve => { complete = resolve })
    return snapshot(path === '/configure' || delay ? 20 : 1)
  })
  t.after(() => controller.stop())
  controller.start(); await settle(); delay = true
  const polling = controller.refresh()
  await settle()
  await controller.configure({ comfy_url: 'http://127.0.0.1:8189' }, 'renderer')
  complete!(snapshot(1)); await polling
  assert.equal(views.at(-1)?.snapshot?.revision, 20)
})

test('concurrent refreshes share the active read', async t => {
  let reads = 0
  let complete: ((value: Snapshot) => void) | undefined
  const controller = new ReadinessController(() => {}, async path => {
    if (path === '') { reads++; return new Promise(resolve => { complete = resolve }) }
    return snapshot()
  })
  t.after(() => controller.stop())
  controller.start(); await controller.refresh(); await controller.refresh()
  assert.equal(reads, 1)
  complete!(snapshot()); await settle()
})

test('RPG install is explicit and accepts verified installation independently of provider state', async t => {
  let writes = 0
  const views: View[] = []
  const controller = new ReadinessController(view => views.push(view), async (path, body) => {
    const value = snapshot()
    if (path === MODULE_INSTALL_PATH) {
      writes++; assert.deepEqual(body, {})
      value.module.installed = true
      value.module.status = 'ready'
      value.stage = 'studio'
    }
    return value
  })
  t.after(() => controller.stop()); controller.start(); await settle()
  assert.equal(writes, 0)
  assert.equal(await controller.installRpg(), true)
  assert.equal(writes, 1)
  assert.equal(views.at(-1)?.snapshot?.module.installed, true)
  assert.equal(stageAvailable(views.at(-1)!.snapshot!, 'studio'), true)
})

test('a lost installation reply is reconciled by reads without repeating the install', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let writes = 0, installed = false
  const views: View[] = []
  const controller = new ReadinessController(view => views.push(view), async path => {
    if (path === MODULE_INSTALL_PATH) { writes++; installed = true; throw new Error('Connection lost.') }
    const value = snapshot(); value.module.installed = installed
    return value
  })
  t.after(() => controller.stop()); controller.start(); await settle()
  assert.equal(await controller.installRpg(), false)
  assert.match(views.at(-1)?.error ?? '', /Connection lost/)
  t.mock.timers.tick(30000); await settle()
  assert.equal(writes, 1)
  assert.equal(views.at(-1)?.snapshot?.module.installed, true)
})

test('mount restart reads immediately and ignores the previous mount response', async t => {
  let complete!: (value: Snapshot) => void
  let reads = 0
  const views: View[] = []
  const controller = new ReadinessController(view => views.push(view), async path => {
    if (path === '' && ++reads === 1) return new Promise(resolve => { complete = resolve })
    return snapshot(10)
  })
  t.after(() => controller.stop()); controller.start(); controller.stop(); controller.start(); await settle()
  assert.equal(views.at(-1)?.snapshot?.revision, 10)
  complete(snapshot(1)); await settle()
  assert.equal(views.at(-1)?.snapshot?.revision, 10)
})

test('a late failed read cannot revoke a successfully saved configuration', async t => {
  let delayed = false
  let reject!: (reason: Error) => void
  const views: View[] = []
  const controller = new ReadinessController(view => views.push(view), async path => {
    if (delayed && path === '') return new Promise((_resolve, failure) => { reject = failure })
    return snapshot(delayed ? 10 : 1)
  })
  t.after(() => controller.stop()); controller.start(); await settle(); delayed = true
  const polling = controller.refresh(); await settle()
  await controller.configure({ deepinfra_model: 'prompt-model' }, 'writer')
  reject(new Error('Previous request failed.')); await polling
  assert.equal(views.at(-1)?.connected, true)
  assert.equal(views.at(-1)?.snapshot?.revision, 10)
})
