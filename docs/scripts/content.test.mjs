import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs';
import { join, win32 } from 'node:path';
import { tmpdir } from 'node:os';
import { containedPath, linkTarget, route, transform, navigation } from './content.mjs';

test('bundle containment supports Windows and rejects parent and cross-drive paths', () => {
  const root = 'C:\\castden\\server\\static\\docs';
  assert.equal(containedPath(root, win32.resolve(root, 'index.html'), win32), true);
  for (const path of ['..\\secret.txt', 'C:\\castden\\server\\static\\docs-other\\index.html', 'D:\\index.html']) {
    assert.equal(containedPath(root, win32.resolve(root, path), win32), false);
  }
});

test('sidebar includes the generated User Guide chapters', () => {
  const entries = navigation('user-guide');
  assert.ok(entries.some(entry => entry.link === '/user-guide/installation/'));
  assert.ok(entries.some(entry => entry.link === '/user-guide/cheat-sheet/'));
  assert.ok(entries.every(entry => entry.label && entry.link.startsWith('/user-guide/')));
});

test('Markdown links and fragments become local site routes without rewriting commands', () => {
  const dir = mkdtempSync(join(tmpdir(), 'castden-documentation-'));
  try {
    const first = { file: join(dir, 'first.md'), output: 'user-guide/index.md' };
    const next = { file: join(dir, 'next.md'), output: 'user-guide/setup.md' };
    writeFileSync(first.file, '# First steps\n\n[Continue](next.md#renderer)\n\n```sh\ncat next.md\n```\n');
    writeFileSync(next.file, '# Setup\n\n## Renderer\n');
    const result = transform(first, [first, next]);
    assert.match(result.markdown, /title: First steps/);
    assert.match(result.markdown, /\[Continue\]\(\/docs\/user-guide\/setup\/#renderer\)/);
    assert.match(result.markdown, /cat next\.md/);
    assert.equal(result.search.url, '/docs/user-guide/');
    assert.equal(route('index.md'), '/docs/');
  } finally { rmSync(dir, { recursive: true, force: true }); }
});

test('unknown routes, source escape and active link schemes fail during preparation', () => {
  const page = { file: '/tmp/guide.md', output: 'user-guide/index.md' };
  for (const url of ['missing.md', '/does-not-exist/', '../../secret', 'javascript:alert(1)', 'data:text/html,x']) {
    assert.throws(() => linkTarget(url, page.file, [page]));
  }
  assert.equal(linkTarget('https://example.org/docs', page.file, [page]).external, true);
  assert.equal(linkTarget('#renderer', page.file, [page]).url, '#renderer');
});
