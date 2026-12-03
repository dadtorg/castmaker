                                                                         
import { spawn } from 'node:child_process'
import { context, prepare } from './lib/bootstrap.mjs'

export async function managedSetup(args) {
  const ctx = context({ log: (message) => console.error(message) })
  const installed = await prepare(ctx)
  return await new Promise((resolve) => {
    const child = spawn(installed.python, ['-m', 'installer.managed.cli', ...args], {
      cwd: ctx.root, env: ctx.env, stdio: 'inherit', windowsHide: true,
    })
    child.once('error', () => { console.error('Castmaker could not launch the prepared installer. Run setup again.'); resolve(1) })
    child.once('exit', (code, signal) => resolve(code ?? (signal === 'SIGINT' ? 130 : 1)))
  })
}
