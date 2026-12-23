/* Mount after the original clock and profiles exist. The clock keeps ownership of its input. */
(function () {
  const api = window.AvalonUI = window.AvalonUI || {};
  api.timeline = function ({ root, state }) {
    const clock = root.querySelector('.clock');
    if (!clock) throw new Error('Timeline requires the forecast clock');
    const controls = document.createElement('div');
    controls.className = 'avalon-timeline-controls';
    controls.innerHTML = '<button type="button" data-action="compact" aria-label="Show forecast timeline">Timeline</button><button type="button" data-action="expanded" aria-label="Expand forecast graphs">Graphs</button><button type="button" data-action="hidden" aria-label="Hide forecast timeline">Hide</button><button type="button" data-step="-1" aria-label="Previous forecast hour">−1h</button><button type="button" data-step="1" aria-label="Next forecast hour">+1h</button>';
    const handle = document.createElement('div');
    handle.className = 'avalon-timeline-resize'; handle.tabIndex = 0;
    handle.setAttribute('role', 'separator'); handle.setAttribute('aria-orientation', 'horizontal');
    handle.setAttribute('aria-label', 'Resize forecast graphs');
    root.append(controls, handle);
    let drag = null, preview = false, pointerHeld = false, closeTimer = null;
    const fine = matchMedia('(hover:hover) and (pointer:fine)');
    const within = node => node instanceof Node && [clock, controls, handle].some(el => el.contains(node));
    function cancelClose() { clearTimeout(closeTimer); closeTimer = null; }
    function scheduleClose() {
      cancelClose();
      closeTimer = setTimeout(() => {
        if (!pointerHeld && !within(document.activeElement)) { preview = false; render(); }
      }, 300);
    }
    function pointerMove(e) {
      if (!fine.matches || e.pointerType === 'touch' || root.dataset.avalonView !== 'map') return;
      const s = state.get();
      if (s.timeline !== 'hidden' || s.focus) return;
      if (within(e.target) || e.clientY >= innerHeight - 12) {
        cancelClose(); if (!preview) { preview = true; render(); }
      } else if (!pointerHeld) scheduleClose();
    }
    function pointerDown(e) { if (within(e.target)) { pointerHeld = true; cancelClose(); } }
    function pointerUp() { pointerHeld = false; scheduleClose(); }
    function focusIn(e) { if (within(e.target)) cancelClose(); }
    function focusOut() { scheduleClose(); }
    document.addEventListener('pointermove', pointerMove);
    document.addEventListener('pointerdown', pointerDown);
    document.addEventListener('pointerup', pointerUp);
    document.addEventListener('pointercancel', pointerUp);
    document.addEventListener('focusin', focusIn);
    document.addEventListener('focusout', focusOut);
    const clamp = n => Math.max(Math.min(120, innerHeight * .6), Math.min(innerHeight * .6, n));
    function render() {
      const s = state.get();
      if (s.timeline !== 'hidden' || s.focus) preview = false;
      const mode = s.focus ? 'hidden' : preview ? 'compact' : s.timeline;
      root.dataset.avalonTimeline = mode;
      const height = mode === 'expanded' ? clamp(Number.isFinite(s.height) ? s.height : 260) : mode === 'compact' ? (innerWidth < 700 ? 92 : 56) : 32;
      root.style.setProperty('--avalon-timeline-height', height + 'px');
      handle.setAttribute('aria-valuemin', String(Math.min(120, innerHeight * .6)));
      handle.setAttribute('aria-valuemax', String(Math.floor(innerHeight * .6)));
      handle.setAttribute('aria-valuenow', String(Math.round(height)));
      controls.querySelector('[data-action="expanded"]').setAttribute('aria-expanded', String(mode === 'expanded'));
    }
    controls.onclick = e => {
      const button = e.target.closest('button'); if (!button) return;
      if (button.dataset.action) { preview = false; cancelClose(); state.patch({timeline:button.dataset.action, focus:false}); }
      else {
        const input = clock.querySelector('input[type="range"]');
        if (input) { input.value = String(Number(input.value) + Number(button.dataset.step)); input.dispatchEvent(new Event('input', {bubbles:true})); }
      }
    };
    handle.onpointerdown = e => { if (e.button !== 0) return; drag = {y:e.clientY, height:clamp(state.get().height || 260)}; handle.setPointerCapture(e.pointerId); e.preventDefault(); };
    handle.onpointermove = e => { if (drag) state.patch({height:clamp(drag.height + drag.y - e.clientY)}); };
    handle.onpointerup = handle.onpointercancel = handle.onlostpointercapture = () => { drag = null; };
    handle.onkeydown = e => {
      const height = clamp(state.get().height || 260);
      const next = {ArrowUp:height+20,ArrowDown:height-20,Home:120,End:innerHeight*.6}[e.key];
      if (next !== undefined) { e.preventDefault(); state.patch({height:clamp(next)}); }
    };
    const unsubscribe = state.subscribe(render);
    addEventListener('resize', render); render();
    return () => { cancelClose();
      document.removeEventListener('pointermove', pointerMove);
      document.removeEventListener('pointerdown', pointerDown);
      document.removeEventListener('pointerup', pointerUp);
      document.removeEventListener('pointercancel', pointerUp);
      document.removeEventListener('focusin', focusIn);
      document.removeEventListener('focusout', focusOut);
      unsubscribe(); removeEventListener('resize', render); controls.remove(); handle.remove(); delete root.dataset.avalonTimeline; root.style.removeProperty('--avalon-timeline-height'); };
  };
})();
