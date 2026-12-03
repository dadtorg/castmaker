import { readFileSync, writeFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import { spawnSync } from 'node:child_process';
import { BUNDLE, DOCS, hash, posix, sourceInputs, walk } from './content.mjs';
import { prepare } from './prepare.mjs';

const before = sourceInputs();
const checked = spawnSync(process.execPath, [join(DOCS, 'scripts/link-check.mjs')], { stdio: 'inherit' });
if (checked.status !== 0) process.exit(checked.status ?? 1);
prepare();
const built = spawnSync(process.execPath, [join(DOCS, 'node_modules/astro/astro.js'), 'build'], {
  cwd: DOCS, env: { ...process.env, ASTRO_TELEMETRY_DISABLED: '1' }, stdio: 'inherit',
});
if (built.status !== 0) process.exit(built.status ?? 1);
if (JSON.stringify(before) !== JSON.stringify(sourceInputs())) throw new Error('Documentation source changed during build. Run the build again.');
const files = Object.fromEntries(walk(BUNDLE).filter(p => p !== join(BUNDLE, 'manifest.json')).map(p => {
  const data = readFileSync(p);
  return [posix(relative(BUNDLE, p)), { sha256: hash(data), bytes: data.length }];
}));
writeFileSync(join(BUNDLE, 'manifest.json'), JSON.stringify({ schema: 1, base: '/docs/', inputs: before, files }, null, 2) + '\n');
console.log(`Packaged ${Object.keys(files).length} local documentation assets.`);
