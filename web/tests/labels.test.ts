import assert from 'node:assert/strict'
import { test } from 'node:test'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const SRC = fileURLToPath(new URL('../src', import.meta.url))
const CATALOG_I18N = join(SRC, 'catalog', 'i18n')
const EN = JSON.parse(readFileSync(join(SRC, 'catalog', 'locales.en.json'), 'utf8')) as Record<string, string>

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name: string) => {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) return sources(path)
    return /\.tsx?$/.test(name) && !name.endsWith('.d.ts') ? [path] : []
  })
}

function needs(text: string): string[] {
  const names = new Set<string>()
  let depth = 0
  for (let i = 0; i < text.length; i += 1) {
    if (text[i] === '{') {
      if (depth === 0) {
        const match = /^\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*[,}]/.exec(text.slice(i))
        if (match) names.add(match[1]!)
      }
      depth += 1
    } else if (text[i] === '}') {
      depth = Math.max(0, depth - 1)
    }
  }
  return [...names]
}

function usesCatalogLabels(path: string, source: string): boolean {
  for (const match of source.matchAll(/import\s*\{[^}]*\bt\b[^}]*\}\s*from\s*['"]([^'"]+)['"]/g)) {
    if (resolve(dirname(path), match[1]!) === CATALOG_I18N) return true
  }
  return false
}

function callArguments(source: string, open: number): string {
  let depth = 0
  for (let i = open; i < source.length; i += 1) {
    if ('([{'.includes(source[i]!)) depth += 1
    else if (')]}'.includes(source[i]!)) {
      depth -= 1
      if (depth === 0) return source.slice(open + 1, i)
    }
  }
  return source.slice(open + 1)
}

test('every label call passes the values its English text names', () => {
  const missing: string[] = []
  for (const path of sources(SRC)) {
    const source = readFileSync(path, 'utf8')
    if (!usesCatalogLabels(path, source)) continue
    for (const match of source.matchAll(/\bt\(\s*(['"])([^'"]+)\1/g)) {
      const names = needs(EN[match[2]!] ?? '')
      if (names.length === 0) continue
      const open = match.index! + match[0].indexOf('(')
      const args = callArguments(source, open)
      const rest = args.slice(args.indexOf(match[2]!) + match[2]!.length + 1)
      const line = source.slice(0, match.index).split('\n').length
      const where = `${relative(SRC, path)}:${line} ${match[2]}`
      if (!/^\s*,/.test(rest)) {
        missing.push(`${where} passes nothing, needs ${names.join(', ')}`)
        continue
      }
      if (!/^\s*,\s*\{/.test(rest)) continue
      const absent = names.filter((name) => !new RegExp(`(^|[{,\\s])${name}\\s*[:,}]`).test(rest))
      if (absent.length) missing.push(`${where} leaves out ${absent.join(', ')}`)
    }
  }
  assert.deepEqual(missing, [])
})
