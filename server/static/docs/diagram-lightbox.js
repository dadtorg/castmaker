// Diagram lightbox — click a mermaid diagram to enlarge, drag to pan, wheel to zoom.
// Click any rendered mermaid SVG to open it in a full-screen overlay.
// Wheel scrolls to zoom, drag pans, Esc or background click closes.
// Zero dependencies. Re-runs on Astro view transitions.

(function () {
  if (typeof document === 'undefined') return;

  function ensureOverlay() {
    let overlay = document.getElementById('sc-diagram-lightbox');
    if (overlay) return overlay;

    overlay = document.createElement('div');
    overlay.id = 'sc-diagram-lightbox';
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.setAttribute('aria-label', 'Diagram lightbox');
    overlay.style.cssText =
      'position:fixed;inset:0;z-index:9999;display:none;background:rgba(8,8,7,0.94);' +
      'cursor:zoom-out;align-items:center;justify-content:center;padding:2rem;backdrop-filter:blur(4px);';

    const stage = document.createElement('div');
    stage.id = 'sc-diagram-lightbox-stage';
    stage.style.cssText =
      'position:relative;width:100%;height:100%;overflow:hidden;cursor:grab;display:flex;align-items:center;justify-content:center;';
    overlay.appendChild(stage);

    const hint = document.createElement('div');
    hint.textContent = 'Scroll to zoom · Drag to pan · Esc to close';
    hint.style.cssText =
      'position:absolute;bottom:1.2rem;left:50%;transform:translateX(-50%);' +
      "font-family:'Inter',system-ui,sans-serif;font-size:0.75rem;letter-spacing:0.1em;" +
      'text-transform:uppercase;color:#a5a39e;background:rgba(28,28,26,0.85);' +
      'padding:0.45rem 0.85rem;border:1px solid #2a2927;border-radius:3px;pointer-events:none;';
    overlay.appendChild(hint);

    const closeBtn = document.createElement('button');
    closeBtn.setAttribute('aria-label', 'Close diagram');
    closeBtn.textContent = '×';
    closeBtn.style.cssText =
      'position:absolute;top:1.2rem;right:1.2rem;background:rgba(28,28,26,0.85);' +
      'border:1px solid #2a2927;color:#C4A882;font-size:1.5rem;line-height:1;width:2.4rem;height:2.4rem;' +
      "border-radius:3px;cursor:pointer;font-family:'Inter',system-ui,sans-serif;";
    closeBtn.addEventListener('click', function (e) {
      e.stopPropagation();
      close();
    });
    overlay.appendChild(closeBtn);

    overlay.addEventListener('click', function (e) {
      if (e.target === overlay) close();
    });

    document.body.appendChild(overlay);
    return overlay;
  }

  let state = { scale: 1, tx: 0, ty: 0, dragging: false, startX: 0, startY: 0, target: null };
  let opener = null;
  let previousOverflow = '';

  function applyTransform() {
    if (!state.target) return;
    state.target.style.transform =
      'translate(' + state.tx + 'px,' + state.ty + 'px) scale(' + state.scale + ')';
  }

  function open(sourceSvg) {
    const overlay = ensureOverlay();
    const stage = overlay.querySelector('#sc-diagram-lightbox-stage');
    stage.innerHTML = '';

    const clone = sourceSvg.cloneNode(true);
    clone.removeAttribute('tabindex');
    clone.removeAttribute('role');
    clone.removeAttribute('style');
    clone.style.maxWidth = '92vw';
    clone.style.maxHeight = '86vh';
    clone.style.width = 'auto';
    clone.style.height = 'auto';
    clone.style.transformOrigin = 'center center';
    clone.style.transition = 'transform 0.05s linear';
    stage.appendChild(clone);

    state = { scale: 1, tx: 0, ty: 0, dragging: false, startX: 0, startY: 0, target: clone };
    opener = sourceSvg;
    previousOverflow = document.body.style.overflow;
    overlay.style.display = 'flex';
    document.body.style.overflow = 'hidden';
    overlay.querySelector('button').focus();
  }

  function close() {
    const overlay = document.getElementById('sc-diagram-lightbox');
    if (!overlay || !state.target) return;
    overlay.style.display = 'none';
    document.body.style.overflow = previousOverflow;
    state.target = null;
    opener?.focus();
  }

  function onWheel(e) {
    if (!state.target) return;
    e.preventDefault();
    const delta = -e.deltaY * 0.0015;
    const next = Math.min(8, Math.max(0.4, state.scale * (1 + delta)));
    state.scale = next;
    applyTransform();
  }

  function onMouseDown(e) {
    if (!state.target) return;
    if (e.target.id === 'sc-diagram-lightbox') return;
    state.dragging = true;
    state.startX = e.clientX - state.tx;
    state.startY = e.clientY - state.ty;
    const stage = document.getElementById('sc-diagram-lightbox-stage');
    if (stage) stage.style.cursor = 'grabbing';
  }

  function onMouseMove(e) {
    if (!state.dragging) return;
    state.tx = e.clientX - state.startX;
    state.ty = e.clientY - state.startY;
    applyTransform();
  }

  function onMouseUp() {
    state.dragging = false;
    const stage = document.getElementById('sc-diagram-lightbox-stage');
    if (stage) stage.style.cursor = 'grab';
  }

  function onKey(e) {
    if (!state.target) return;
    if (e.key === 'Escape') close();
    if (e.key === 'Tab') {
      e.preventDefault();
      document.querySelector('#sc-diagram-lightbox button').focus();
    }
  }

  function wireGlobalListeners() {
    if (window.__scDiagramListenersInstalled) return;
    window.__scDiagramListenersInstalled = true;
    document.addEventListener('wheel', function (e) {
      const overlay = document.getElementById('sc-diagram-lightbox');
      if (overlay && overlay.style.display === 'flex') onWheel(e);
    }, { passive: false });
    document.addEventListener('mousedown', onMouseDown);
    document.addEventListener('mousemove', onMouseMove);
    document.addEventListener('mouseup', onMouseUp);
    document.addEventListener('keydown', onKey);
  }

  function attachToDiagrams() {
    const svgs = document.querySelectorAll('.mermaid svg, pre.mermaid svg');
    svgs.forEach(function (svg) {
      if (svg.dataset.scLightbox === '1') return;
      svg.dataset.scLightbox = '1';
      svg.style.cursor = 'zoom-in';
      svg.setAttribute('tabindex', '0');
      svg.setAttribute('role', 'button');
      svg.setAttribute('aria-label', 'Open diagram in lightbox');
      svg.addEventListener('click', function () {
        open(svg);
      });
      svg.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          open(svg);
        }
      });
    });
  }

  function init() {
    wireGlobalListeners();
    attachToDiagrams();
    // Mermaid renders client-side asynchronously, so poll briefly until SVGs appear.
    let tries = 0;
    const interval = setInterval(function () {
      tries++;
      attachToDiagrams();
      if (tries > 30) clearInterval(interval);
    }, 300);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  // Astro view-transitions support
  document.addEventListener('astro:page-load', init);
})();
