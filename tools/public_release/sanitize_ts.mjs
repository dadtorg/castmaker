import fs from 'node:fs'
import path from 'node:path'
import { createRequire } from 'node:module'
const [root, filename] = process.argv.slice(2)
const require = createRequire(path.resolve(root, 'web/package.json'))
const ts = require('typescript')
const original = fs.readFileSync(filename, 'utf8')
const kind = filename.endsWith('.tsx') ? ts.ScriptKind.TSX : filename.endsWith('.ts') ? ts.ScriptKind.TS : ts.ScriptKind.JS
const parse = text => ts.createSourceFile(filename, text, ts.ScriptTarget.Latest, true, kind)
const source = parse(original)
if (source.parseDiagnostics.length) throw new Error('Source parse failed')
                                                                                     
const protectedComment = /(?:SPDX|@ts-|<reference\s|@jsx|@license|@preserve|copyright|eslint|prettier|istanbul|c8\s|vite-ignore|#__PURE__)/i
const comments = new Map()
const walk = node => {
  for (const range of [...(ts.getLeadingCommentRanges(original, node.pos) ?? []), ...(ts.getTrailingCommentRanges(original, node.end) ?? [])]) {
    const value = original.slice(range.pos, range.end)
    if (!protectedComment.test(value)) comments.set(range.pos, range)
  }
  for (const child of node.getChildren(source)) walk(child)
}
walk(source)
let cleaned = original
for (const range of [...comments.values()].sort((a, b) => b.pos - a.pos)) {
  const raw = original.slice(range.pos, range.end)
  let replacement = raw.replace(/[^\r\n]/g, ' ')
  const contract = 'MOVE, DO NOT RECLAIM'
  const at = raw.indexOf(contract)
  if (at >= 0) {
    replacement = raw.slice(0, 2) + replacement.slice(2)
    replacement = replacement.slice(0, at) + contract + replacement.slice(at + contract.length)
    if (raw.startsWith('/*')) replacement = replacement.slice(0, -2) + '*/'
  }
  cleaned = cleaned.slice(0, range.pos) + replacement + cleaned.slice(range.end)
}
const next = parse(cleaned)
if (next.parseDiagnostics.length) throw new Error('Sanitized parse failed')
const options = { target: ts.ScriptTarget.ESNext, module: ts.ModuleKind.ESNext, jsx: ts.JsxEmit.Preserve, removeComments: true }
const compile = input => filename.endsWith('.d.ts') ? input : ts.transpileModule(input, { compilerOptions: options, fileName: filename }).outputText
const canonical = value => {
  const file = parse(compile(value))
  const encode = node => {
    const children = []
    ts.forEachChild(node, child => { children.push(encode(child)) })
    const flags = node.flags & (ts.NodeFlags.Let | ts.NodeFlags.Const | ts.NodeFlags.Using | ts.NodeFlags.AwaitUsing | ts.NodeFlags.OptionalChain)
    return [node.kind, flags, node.operator ?? null, node.isTypeOnly ?? false, node.kind !== ts.SyntaxKind.SourceFile && typeof node.text === 'string' ? node.text : '', children]
  }
  return JSON.stringify(encode(file))
}
if (canonical(original) !== canonical(cleaned)) throw new Error('Sanitization changed emitted JavaScript')
process.stdout.write(cleaned)
