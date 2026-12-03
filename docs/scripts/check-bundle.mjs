import { readFileSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';
import { BUNDLE, containedPath, hash, posix, sourceInputs, walk } from './content.mjs';

const manifest = JSON.parse(readFileSync(join(BUNDLE, 'manifest.json'), 'utf8'));
if (manifest.schema !== 1 || manifest.base !== '/docs/') throw new Error('Unsupported documentation manifest.');
if (JSON.stringify(manifest.inputs) !== JSON.stringify(sourceInputs())) throw new Error('Documentation source and bundled site differ. Rebuild the documentation.');
const names = walk(BUNDLE).map(p => posix(relative(BUNDLE, p))).filter(p => p !== 'manifest.json').sort();
if (JSON.stringify(names) !== JSON.stringify(Object.keys(manifest.files).sort())) throw new Error('The documentation bundle inventory changed.');
for (const name of names) {
  const file = resolve(BUNDLE, name);
  if (!containedPath(BUNDLE, file)) throw new Error('Unsafe documentation path.');
  const data = readFileSync(file), expected = manifest.files[name];
  if (data.length !== expected.bytes || hash(data) !== expected.sha256) throw new Error(`Documentation asset changed: ${name}`);
}
console.log(`Verified ${names.length} bundled assets and ${Object.keys(manifest.inputs).length} source inputs.`);
