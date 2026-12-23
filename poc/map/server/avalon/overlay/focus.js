(function () {
  const UI = window.AvalonUI = window.AvalonUI || {};
  const KEY = 'avalon.panels.v1';
  UI.createState = function () {
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch {}
    let value = { pinned: false, drawer: 'closed', timeline: 'compact', height: 260, focus: false };
    const listeners = new Set();
    const valid = input => {
      const next = {};
      if (!input || typeof input !== 'object') return next;
      if (typeof input.pinned === 'boolean') next.pinned = input.pinned;
      if (typeof input.focus === 'boolean') next.focus = input.focus;
      if (['closed','preview','open'].includes(input.drawer)) next.drawer = input.drawer;
      if (['hidden','compact','expanded'].includes(input.timeline)) next.timeline = input.timeline;
      if (Number.isFinite(input.height)) next.height = Math.min(900, Math.max(120, input.height));
      return next;
    };
    const initial = valid(saved);
    for (const key of ['pinned','timeline','height']) if (key in initial) value[key] = initial[key];
    if (value.pinned) value.drawer = 'open';
    function patch(input) {
      const update = valid(input), before = value;
      value = { ...value, ...update };
      if (matchMedia('(max-width: 700px)').matches && (value.pinned || value.drawer !== 'closed') && value.timeline === 'expanded') {
        if (update.timeline !== 'expanded' && (update.pinned === true || ['open','preview'].includes(update.drawer))) value.timeline = 'compact';
        else { value.drawer = 'closed'; value.pinned = false; }
      }
      if (Object.keys(value).every(k => value[k] === before[k])) return;
      try { localStorage.setItem(KEY, JSON.stringify({pinned:value.pinned,timeline:value.timeline,height:value.height})); } catch {}
      for (const listener of [...listeners]) listener({ ...value });
    }
    patch({timeline:value.timeline});
    return {
      get: () => ({ ...value }), patch,
      subscribe(listener) { listeners.add(listener); listener({ ...value }); return () => listeners.delete(listener); }
    };
  };
  UI.focus = function ({ root = document.body, state }) {
    const button = document.createElement('button');
    button.className = 'avalon-focus-button';
    button.type = 'button';
    button.setAttribute('aria-keyshortcuts', 'F');
    root.append(button);
    let prior = null, returnTo = null;
    const isMap = () => root.dataset.avalonView === 'map';
    function restoreFocus() {
      const target = returnTo?.isConnected && !returnTo.closest('[inert]') ? returnTo : button;
      target.focus({preventScroll:true});
    }
    function toggle() {
      if (!isMap()) return;
      const current = state.get();
      if (current.focus) state.patch({ ...prior, focus:false });
      else {
        prior = {drawer:current.drawer,timeline:current.timeline,pinned:current.pinned};
        returnTo = document.activeElement;
        state.patch({focus:true});
        button.focus({preventScroll:true});
      }
    }
    button.onclick = toggle;
    let wasFocus = state.get().focus;
    const unsubscribe = state.subscribe(current => {
      root.dataset.avalonFocus = String(current.focus);
      button.textContent = current.focus ? 'Show controls' : 'Focus map';
      button.setAttribute('aria-pressed', String(current.focus));
      if (wasFocus && !current.focus) restoreFocus();
      wasFocus = current.focus;
    });
    function keydown(event) {
      if (!isMap() || event.defaultPrevented || event.repeat || event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target;
      if (event.key.toLowerCase() === 'f') {
        if (target.closest('input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"]')) return;
        event.preventDefault(); toggle();
      } else if (event.key === 'Escape') {
        const s = state.get();
        // Native controls keep their Escape behavior while being edited.
        if (target.closest('input,textarea,select,[contenteditable]:not([contenteditable="false"])')) return;
        if ((s.pinned || s.drawer !== 'closed') && !s.focus) state.patch({drawer:'closed',pinned:false});
        else if (s.timeline === 'expanded' && !s.focus) state.patch({timeline:'compact'});
        else if (s.focus) toggle();
        else return;
        event.preventDefault();
      }
    }
    function resize() { state.patch({}); }
    document.addEventListener('keydown', keydown);
    window.addEventListener('resize', resize);
    return () => {
      unsubscribe(); document.removeEventListener('keydown', keydown);
      window.removeEventListener('resize', resize); button.remove();
      delete root.dataset.avalonFocus;
    };
  };
})();
