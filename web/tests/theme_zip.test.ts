import assert from 'node:assert/strict'
import { after, test } from 'node:test'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { build } from 'esbuild'

const webRoot = fileURLToPath(new URL('..', import.meta.url))
const bundleRoot = await mkdtemp(join(tmpdir(), 'castmaker-theme-zip-'))
after(() => rm(bundleRoot, { recursive: true, force: true }))

const entry = `
  export {firstInstall, isThemeZip, OPEN_THEMES, SETTINGS_TAB_KEY} from './src/catalog/components/ThemesPanel.tsx';
  export {MACHINE_START as installStart} from './src/catalog/components/ThemeInstall.tsx';
  export {MACHINE_START as pillStart} from './src/MachinePill.tsx';
`
await build({
  stdin: { contents: entry, resolveDir: webRoot, loader: 'tsx' },
  bundle: true, platform: 'node', format: 'cjs', outfile: join(bundleRoot, 'theme.cjs'),
  logLevel: 'silent', jsx: 'automatic',
})
const require = createRequire(import.meta.url)
const theme = require(join(bundleRoot, 'theme.cjs')) as {
  firstInstall: (gb: number, hourly: number | null, perGb: number) => { minutes: number; cost: number | null; monthly: number }
  isThemeZip: (file: { name: string } | null) => boolean
  OPEN_THEMES: string
  SETTINGS_TAB_KEY: string
  installStart: string
  pillStart: string
}

test('a theme zip is told apart from a drop-in file', () => {
  assert.equal(theme.isThemeZip({ name: 'Models-v4.ZIP' }), true)
  assert.equal(theme.isThemeZip({ name: 'set.json' }), false)
  assert.equal(theme.isThemeZip(null), false)
})

test('the first install names its minutes, its cost and the drive it adds', () => {
  const plan = theme.firstInstall(34.4, 0.69, 0.07)
  assert.ok(plan.minutes >= 8 && plan.minutes <= 15, String(plan.minutes))
  assert.ok(plan.cost !== null && Math.abs(plan.cost - (0.69 * plan.minutes) / 60) < 1e-9)
  assert.ok(Math.abs(plan.monthly - 34.4 * 0.07) < 1e-9)
  assert.equal(theme.firstInstall(34.4, null, 0.07).cost, null)
})

test('the install dialog starts the machine through the pill and opens the themes tab', () => {
  assert.equal(theme.installStart, theme.pillStart)
  assert.equal(theme.SETTINGS_TAB_KEY, 'castden.settings_tab')
  assert.ok(theme.OPEN_THEMES.length > 0)
})
