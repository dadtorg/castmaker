                                                                                
  
               
  
                                                                             
                                
  
                                                                                
                                                                             
                                                                           
                                                                               
                                                                              
                    
  
                                                                                
                                                    
                                                                                
                                                                                
                                                                            
                                                                               
                                                                               
                                                                               
                       
  
                                                                                
                                                                  
                                                                                
                                                                           
                                                                              
                                                                              
                                                                            
                                                                      
                                                                            
   
import {
  findNpm,
  findPython,
  Refusal,
  ROOT,
  runsCleanly,
  WEB,
  webDependencies,
} from './lib/toolchain.mjs'
import { once } from './lib/processes.mjs'

const PASSED = 'passed'
const FAILED = 'failed'
const NOT_RUN = 'not run'

function pytestInstalled(python) {
  const spelled = [python.command, ...python.args].join(' ')
  if (runsCleanly(python.command, [...python.args, '-c', 'import pytest'])) return
  throw new Refusal(
    'pytest is not installed for this interpreter, so the Python suite cannot run.',
    [
      'It is the one development dependency pyproject.toml declares. Install',
      'the project with it:',
      `    ${spelled} -m pip install -e ".[dev]"`,
    ],
  )
}

async function attempt(name, prepare) {
  try {
    const spec = prepare()
    process.stdout.write(`\n  ${name}\n\n`)
    const code = await once(spec)
    return { name, verdict: code === 0 ? PASSED : FAILED, detail: `exit ${code}` }
  } catch (error) {
    if (!(error instanceof Refusal)) throw error
    return { name, verdict: NOT_RUN, detail: error.headline, remedy: error.remedy }
  }
}

const results = [
  await attempt('Python suite -- pytest', () => {
    const python = findPython()
    pytestInstalled(python)
    return {
      label: 'pytest',
      command: python.command,
      args: [...python.args, '-m', 'pytest'],
      cwd: ROOT,
    }
  }),
  await attempt('Browser application -- typecheck', () => {
    const npm = findNpm()
    webDependencies()
    return {
      label: 'typecheck',
      command: npm,
      args: ['run', 'typecheck'],
      cwd: WEB,
                                                                            
                                                                         
      shell: process.platform === 'win32',
    }
  }),
  await attempt('Browser application -- tests', () => {
                                                                            
                                                                              
                                                                            
                                                                             
                                                                               
      
                                                                             
                                                                            
                                                                             
                                                                               
                                                                               
                                                                             
                                                                           
                                                                       
    const npm = findNpm()
    webDependencies()
                                                                           
    const [major, minor] = process.versions.node.split('.').map(Number)
    if (major < 22 || (major === 22 && minor < 18)) {
      throw new Refusal(
        `Node ${process.versions.node} cannot run the browser application's `
        + 'tests, so they were not run.',
        [
          "web/'s tests are TypeScript executed directly by `node --test`,",
          'which needs a Node that strips types. The typecheck above still',
          'covers the wire contract on every supported Node.',
          '    Install Node 22 or newer to run them.',
        ],
      )
    }
    return {
      label: 'web tests',
      command: npm,
      args: ['test'],
      cwd: WEB,
      shell: process.platform === 'win32',
    }
  }),
]

const summary = ['', '  npm test', '']
for (const result of results) {
  summary.push(`      ${result.verdict.padEnd(8)}  ${result.name}  (${result.detail})`)
  for (const line of result.remedy ?? []) summary.push(`                  ${line}`)
}
summary.push('')
process.stdout.write(summary.join('\n') + '\n')

process.exitCode = results.every((result) => result.verdict === PASSED) ? 0 : 1
