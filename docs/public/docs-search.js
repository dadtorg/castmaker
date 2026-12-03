(() => {
  const dialog = document.querySelector('#docs-search');
  const input = document.querySelector('#docs-query');
  const list = document.querySelector('#docs-results');
  const status = document.querySelector('#docs-search-status');
  if (!dialog || !input || !list || !status) return;
  let index;
  let previousFocus;
  const normalized = text => text.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  async function show() {
    previousFocus = document.activeElement;
    if (!dialog.open) dialog.showModal();
    input.focus();
    if (!index) {
      try {
        const response = await fetch('/docs/search-index.json');
        if (!response.ok) throw new Error('Search is unavailable.');
        index = await response.json();
        if (!Array.isArray(index)) throw new Error('Search is unavailable.');
        index = index.map(page => ({ ...page, haystack: normalized(page.title + ' ' + page.text) }));
        search();
      } catch {
        status.textContent = 'The local search index could not load. Use the sidebar to browse the documentation.';
      }
    }
  }
  function search() {
    if (!index) return;
    const terms = normalized(input.value).trim().split(/\s+/).filter(Boolean);
    list.replaceChildren();
    if (!terms.length) { status.textContent = 'Enter words to search the documentation on this computer.'; return; }
    const results = index.filter(page => terms.every(term => page.haystack.includes(term)))
      .sort((a,b) => terms.filter(t => normalized(b.title).includes(t)).length - terms.filter(t => normalized(a.title).includes(t)).length);
    status.textContent = `${results.length} matching ${results.length === 1 ? 'page' : 'pages'}.`;
    for (const page of results.slice(0, 20)) {
      if (!page.url.startsWith('/docs/')) continue;
      const item = document.createElement('li'), link = document.createElement('a'), excerpt = document.createElement('p');
      link.href = page.url; link.textContent = page.title;
      const position = Math.max(0, normalized(page.text).indexOf(terms[0]) - 55);
      excerpt.textContent = (position ? '… ' : '') + page.text.slice(position, position + 240) + '…';
      item.append(link, excerpt); list.append(item);
    }
  }
  document.querySelectorAll('.docs-search-open').forEach(button => button.addEventListener('click', show));
  input.addEventListener('input', search);
  dialog.addEventListener('close', () => previousFocus?.focus());
  document.addEventListener('keydown', event => {
    if (event.key === '/' && !/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName ?? '') && !document.activeElement?.isContentEditable) {
      event.preventDefault(); show();
    }
  });
})();
