import { createHash } from 'node:crypto';
import { existsSync, lstatSync, readdirSync, readFileSync } from 'node:fs';
import { dirname, extname, isAbsolute, join, relative, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { unified } from 'unified';
import remarkParse from 'remark-parse';
import remarkStringify from 'remark-stringify';
import remarkFrontmatter from 'remark-frontmatter';
import { parse as yamlParse, stringify as yamlStringify } from 'yaml';

export const DOCS = fileURLToPath(new URL('..', import.meta.url));
export const ROOT = resolve(DOCS, '..');
export const CONTENT = join(DOCS, 'src/content/docs');
export const BUNDLE = join(ROOT, 'server/static/docs');
export const SUPPLEMENTS = ['managed-installation.md', 'local-comfy.md', 'themes.md', 'public-release.md'];
export const SOURCE_FILES = ['docs/package.json', 'docs/package-lock.json', 'docs/astro.config.mjs',
  'docs/tsconfig.json', 'docs/src/content.config.ts', 'docs/README.md'];
export const SOURCE_DIRS = ['docs/src/content/docs', 'docs/src/components', 'docs/src/styles', 'docs/public'];
export const SCRIPT_FILES = ['content.mjs', 'prepare.mjs', 'build.mjs', 'check-bundle.mjs',
  'link-check.mjs', 'content.test.mjs'];
export const hash = (bytes) => createHash('sha256').update(bytes).digest('hex');
export const posix = (path) => path.split(sep).join('/');
export function containedPath(base, file, paths = { relative, isAbsolute, sep }) {
  const child = paths.relative(base, file);
  return Boolean(child) && child !== '..' && !child.startsWith('..' + paths.sep) && !paths.isAbsolute(child);
}

export function walk(dir) {
  if (!existsSync(dir)) return [];
  if (lstatSync(dir).isSymbolicLink()) throw new Error(`Symlink is not a documentation input: ${posix(relative(ROOT, dir))}`);
  return readdirSync(dir, { withFileTypes: true }).sort((a,b) => a.name.localeCompare(b.name)).flatMap(entry => {
    const path = join(dir, entry.name);
    if (entry.isSymbolicLink()) throw new Error(`Symlink is not a documentation input: ${posix(relative(ROOT, path))}`);
    return entry.isDirectory() ? walk(path) : [path];
  });
}

export function sourceInputs() {
  const files = [...SOURCE_DIRS.flatMap(p => walk(join(ROOT, p))), ...walk(join(DOCS, 'assets')),
    ...SOURCE_FILES.map(p => join(ROOT, p)), ...SCRIPT_FILES.map(p => join(DOCS, 'scripts', p)),
    ...SUPPLEMENTS.map(p => join(DOCS, p))];
  return Object.fromEntries([...new Set(files)].sort().map(p => {
    if (!existsSync(p) || lstatSync(p).isSymbolicLink()) throw new Error(`Missing or unsafe documentation input: ${posix(relative(ROOT, p))}`);
    return [posix(relative(ROOT, p)), hash(readFileSync(p))];
  }));
}

export function pages() {
  return [...walk(CONTENT).filter(p => extname(p) === '.md').map(file => ({
    file, output: posix(relative(CONTENT, file)),
  })), ...SUPPLEMENTS.map(name => ({ file: join(DOCS, name), output: `reference/${name}` }))];
}

export function route(output) {
  const slug = output.replace(/\.md$/, '').replace(/(^|\/)index$/, '');
  return `/docs/${slug}${slug && !slug.endsWith('/') ? '/' : ''}`;
}

export function navigation(directory) {
  return pages().filter(page => page.output.startsWith(directory + '/')).map(page => {
    const frontmatter = parse(readFileSync(page.file, 'utf8')).children.find(node => node.type === 'yaml');
    const data = frontmatter ? yamlParse(frontmatter.value) : {};
    return { label: data.sidebar?.label || data.title || page.output.split('/').at(-1).replace('.md', ''),
      link: route(page.output).replace(/^\/docs/, ''),
      order: data.sidebar?.order ?? (page.output.endsWith('/index.md') ? 0 : 100) };
  }).sort((a, b) => a.order - b.order || a.label.localeCompare(b.label)).map(({ order, ...item }) => item);
}

export function visit(node, fn) {
  fn(node);
  for (const child of node.children ?? []) visit(child, fn);
}

const processor = unified().use(remarkParse).use(remarkFrontmatter, ['yaml']).use(remarkStringify, { bullet: '-', fences: true });
export const parse = (raw) => processor.parse(raw);
export function textOf(node) {
  if (['text', 'inlineCode', 'code'].includes(node.type)) return node.value;
  return (node.children ?? []).map(textOf).join('');
}

export function linkTarget(url, source, all = pages()) {
  if (/^(?:https?:|mailto:|\/\/)/i.test(url)) return { url, external: true };
  if (/^[a-z][\w+.-]*:/i.test(url)) throw new Error('Unsupported documentation link scheme.');
  const match = url.match(/^([^?#]*)(\?[^#]*)?(#.*)?$/);
  if (!match) throw new Error(`Malformed documentation link: ${url}`);
  const [, encoded, query = '', fragment = ''] = match;
  let path;
  try { path = decodeURIComponent(encoded); } catch { throw new Error(`Malformed documentation link: ${url}`); }
  if (!path) return { url, file: source, fragment };
  const byFile = new Map(all.map(p => [resolve(p.file), p]));
  const byRoute = new Map(all.map(p => [route(p.output), p]));
  if (path.startsWith('/')) {
    const sitePath = path.startsWith('/docs/') ? path : `/docs${path}`;
    const page = byRoute.get(sitePath.endsWith('/') ? sitePath : `${sitePath}/`);
    if (page) return { url: route(page.output) + query + fragment, file: page.file, fragment };
    if (path.startsWith('/docs/assets/')) return { url, file: join(DOCS, path.slice('/docs/'.length)), fragment };
    throw new Error(`Unresolved site link ${url}`);
  }
  const target = resolve(dirname(source), path);
  const page = byFile.get(target);
  if (page) return { url: route(page.output) + query + fragment, file: target, fragment };
  if (target === join(ROOT, 'README.md') || target === join(DOCS, 'README.md')) return { url: '/docs/' + fragment, file: target, fragment: '' };
  const asset = relative(join(DOCS, 'assets'), target);
  if (asset && !asset.startsWith('..') && !isAbsolute(asset) && existsSync(target)) {
    return { url: '/docs/assets/' + posix(asset) + query + fragment, file: target, fragment };
  }
  throw new Error(`Unresolved repository link ${url}`);
}

export function transform(page, all = pages()) {
  const tree = parse(readFileSync(page.file, 'utf8'));
  const fm = tree.children.find(n => n.type === 'yaml');
  let data;
  try { data = fm ? yamlParse(fm.value) : {}; }
  catch (error) { throw new Error(`${posix(relative(ROOT, page.file))}: ${error.message}`); }
  const heading = tree.children.find(n => n.type === 'heading' && n.depth === 1);
  data.title ||= heading ? textOf(heading) : page.output.replace(/\.md$/, '').split('/').at(-1).replaceAll('-', ' ');
  if (heading) tree.children.splice(tree.children.indexOf(heading), 1);
  if (data.hero?.actions) for (const action of data.hero.actions) {
    if (action.link) action.link = linkTarget(action.link, page.file, all).url;
  }
  if (fm) fm.value = yamlStringify(data).trim();
  else tree.children.unshift({ type: 'yaml', value: yamlStringify(data).trim() });
  visit(tree, node => {
    if (['link', 'image', 'definition'].includes(node.type)) node.url = linkTarget(node.url, page.file, all).url;
    if (node.type === 'html') node.value = node.value.replace(/\b(href|src)=(['"])(.*?)\2/g,
      (_, attr, quote, url) => `${attr}=${quote}${linkTarget(url, page.file, all).url}${quote}`);
  });
  const words = [];
  visit(tree, node => { if (['text', 'inlineCode', 'code'].includes(node.type)) words.push(node.value); });
  return { markdown: processor.stringify(tree), search: { title: data.title, url: route(page.output),
    section: page.output.split('/')[0], text: words.join(' ').replace(/\s+/g, ' ').trim() } };
}
