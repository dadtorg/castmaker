import { cpSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { DOCS, pages, transform, walk } from './content.mjs';

export function prepare() {
  const generated = join(DOCS, '.generated');
  rmSync(generated, { recursive: true, force: true });
  mkdirSync(join(generated, 'content'), { recursive: true });
  mkdirSync(join(generated, 'public'), { recursive: true });
  cpSync(join(DOCS, 'public'), join(generated, 'public'), { recursive: true });
  if (walk(join(DOCS, 'assets')).length) cpSync(join(DOCS, 'assets'), join(generated, 'public/assets'), { recursive: true });
  const all = pages(), search = [];
  for (const page of all) {
    const result = transform(page, all);
    const output = join(generated, 'content', page.output);
    mkdirSync(dirname(output), { recursive: true });
    writeFileSync(output, result.markdown);
    search.push(result.search);
  }
  writeFileSync(join(generated, 'public/search-index.json'), JSON.stringify(search));
  console.log(`Prepared ${all.length} documentation pages.`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) prepare();
