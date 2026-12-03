import { readFileSync } from 'node:fs';
import { relative } from 'node:path';
import { ROOT, linkTarget, pages, parse, textOf, visit } from './content.mjs';

const all = pages();
const anchors = new Map();
for (const page of all) {
  const ids = new Set(), used = new Map();
  visit(parse(readFileSync(page.file, 'utf8')), node => {
    if (node.type !== 'heading') return;
    const base = textOf(node).toLowerCase().replace(/[^\p{L}\p{N}_\s-]/gu, '').replace(/\s/g, '-');
    const count = used.get(base) ?? 0;
    used.set(base, count + 1);
    ids.add(count ? `${base}-${count}` : base);
  });
  anchors.set(page.file, ids);
}
let checked = 0;
const faults = [];
for (const page of all) {
  visit(parse(readFileSync(page.file, 'utf8')), node => {
    if (!['link', 'image', 'definition'].includes(node.type)) return;
    checked++;
    try {
      const target = linkTarget(node.url, page.file, all);
      if (target.fragment && anchors.has(target.file)) {
        const id = decodeURIComponent(target.fragment.slice(1));
        if (!anchors.get(target.file).has(id)) throw new Error(`Missing heading ${target.fragment} in ${node.url}`);
      }
      if (node.type === 'image' && !node.alt?.trim()) throw new Error('An image needs descriptive alt text.');
    } catch (error) { faults.push(`${relative(ROOT, page.file)}: ${error.message}`); }
  });
}
for (const fault of faults) console.error(fault);
console.log(`Checked ${checked} links and images across ${all.length} pages; ${faults.length} faults.`);
process.exitCode = faults.length ? 1 : 0;
