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
    let drag = null;
    const clamp = n => Math.max(Math.min(120, innerHeight * .6), Math.min(innerHeight * .6, n));
    function render() {
      const s = state.get(), mode = s.focus ? 'hidden' : s.timeline;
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
      if (button.dataset.action) state.patch({timeline:button.dataset.action, focus:false});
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
    return () => { unsubscribe(); removeEventListener('resize', render); controls.remove(); handle.remove(); delete root.dataset.avalonTimeline; root.style.removeProperty('--avalon-timeline-height'); };
  };
})();
