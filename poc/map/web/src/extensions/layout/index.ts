import type { Extension } from '../api';
import './layout.css';
export default {
  id: 'layout', version: 1,
  activate(context) {
    const app = context.app;
    const shell = app.querySelector<HTMLElement>('#extension-shell')!;
    const nav = shell.querySelector('select')!;
    const close = document.createElement('button');
    close.textContent = 'Close feature · Esc';
    close.className = 'layout-close';
    shell.prepend(close);
    app.classList.add('layout-app');
    let previous: HTMLElement | null = null;
    const dismiss = () => { context.openPanel(''); previous?.focus(); nav.focus(); };
    close.onclick = dismiss;
    const change = () => { previous = document.activeElement as HTMLElement; shell.dataset.expanded = String(Boolean(nav.value)); };
    nav.addEventListener('change', change);
    change();
    const keys = (event: KeyboardEvent) => { if (event.key === 'Escape' && nav.value) { event.preventDefault(); dismiss(); } };
    shell.addEventListener('keydown', keys);
    const sync = new MutationObserver(() => { shell.dataset.expanded = String(Boolean(nav.value)); });
    sync.observe(shell, { childList: true, subtree: true });
    const originalFit = context.basemap.fit;
    const fit = () => {
      const map = context.basemap.getMap();
      if (!map) return;
      map.resize();
      const bounds = map.getContainer().getBoundingClientRect();
      const timeline = app.querySelector('#timeline')!.getBoundingClientRect();
      const phone = bounds.width <= 700;
      const left = phone ? 24 : Math.min(380, bounds.width * .32);
      const bottom = phone ? 40 : Math.max(50, bounds.bottom - timeline.top + 30);
      map.fitBounds([[-60.5, 46.25], [-52, 51.85]], { duration: 0, padding: { top: phone ? 30 : 100, bottom: Math.min(bottom, bounds.height * .45), left, right: phone ? 48 : 90 } });
    };
    context.basemap.fit = fit;
    const fitButton = app.querySelector('#fit')!;
    fitButton.removeEventListener('click', originalFit);
    fitButton.addEventListener('click', fit);
    let frame = 0;
    const schedule = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(fit); };
    const resize = new ResizeObserver(schedule);
    resize.observe(app.querySelector('#timeline')!);
    resize.observe(app.querySelector('#map')!);
    const state = new MutationObserver(schedule);
    state.observe(app, { attributes: true, attributeFilter: ['data-map-state'] });
    schedule();
    return () => { cancelAnimationFrame(frame); resize.disconnect(); state.disconnect(); sync.disconnect(); fitButton.removeEventListener('click', fit); fitButton.addEventListener('click', originalFit); context.basemap.fit = originalFit; close.remove(); nav.removeEventListener('change', change); shell.removeEventListener('keydown', keys); app.classList.remove('layout-app'); };
  },
} satisfies Extension;
