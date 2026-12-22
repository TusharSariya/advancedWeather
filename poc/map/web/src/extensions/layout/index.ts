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
    const dismiss = () => { context.openPanel(''); nav.focus(); };
    close.onclick = dismiss;
    const change = () => { shell.dataset.expanded = String(Boolean(nav.value)); };
    nav.addEventListener('change', change);
    change();
    const keys = (event: KeyboardEvent) => { if (event.key === 'Escape' && nav.value) { event.preventDefault(); dismiss(); } };
    shell.addEventListener('keydown', keys);
    const sync = new MutationObserver(() => { shell.dataset.expanded = String(Boolean(nav.value)); });
    sync.observe(shell, { childList: true, subtree: true });
    const lowerBoundary = () => {
      const timeline = app.querySelector<HTMLElement>('#timeline')!;
      const footer = app.querySelector<HTMLElement>('footer')!;
      const visible = !timeline.hidden && timeline.getClientRects().length > 0;
      return Math.min(window.innerHeight, (visible ? timeline : footer).getBoundingClientRect().top);
    };
    // Native marker activation must not become a map click at synthetic (0,0).
    const markerCleanups: (() => void)[] = [];
    const boundMarkers = new WeakSet<Element>();
    const bindMarkers = () => {
      app.querySelectorAll('.site-marker').forEach(marker => {
        if (boundMarkers.has(marker)) return;
        boundMarkers.add(marker);
        const stop = (event: Event) => event.stopPropagation();
        for (const type of ['click', 'keydown', 'keyup']) marker.addEventListener(type, stop);
        markerCleanups.push(() => { for (const type of ['click', 'keydown', 'keyup']) marker.removeEventListener(type, stop); });
      });
    };
    const markerObserver = new MutationObserver(bindMarkers);
    markerObserver.observe(app.querySelector('#map')!, { childList: true, subtree: true });
    bindMarkers();
    const originalFit = context.basemap.fit;
    const fit = () => {
      const map = context.basemap.getMap();
      if (!map) return;
      map.resize();
      const bounds = map.getContainer().getBoundingClientRect();
      const phone = bounds.width <= 1000;
      const panel = shell.getBoundingClientRect();
      const desiredLeft = phone ? 24 : Math.min(380, bounds.width * .32);
      const desiredRight = phone ? 48 : Math.max(90, bounds.right - panel.left + 36);
      const scale = Math.min(1, Math.max(100, bounds.width - 160) / (desiredLeft + desiredRight));
      const left = desiredLeft * scale;
      const right = desiredRight * scale;
      const bottom = phone ? 64 : Math.max(50, bounds.bottom - lowerBoundary() + 30);
      map.fitBounds([[-60.5, 46.25], [-52, 51.85]], { duration: 0, padding: { top: phone ? 30 : 100, bottom: Math.min(bottom, bounds.height * .45), left, right } });
      app.dataset.layoutReady = 'true';
    };
    context.basemap.fit = fit;
    const fitButton = app.querySelector('#fit')!;
    fitButton.removeEventListener('click', originalFit);
    fitButton.addEventListener('click', fit);
    let frame = 0;
    const schedule = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(fit); };
    // Timeline changes (including replay visibility) must never reset a camera.
    // The right feature lane is reserved even when closed, so opening a panel
    // does not move a manually positioned map either.
    const measurePanel = () => {
      if (window.innerWidth <= 1000) { shell.style.removeProperty('--kit-shell-height'); return; }
      const top = shell.getBoundingClientRect().top;
      shell.style.setProperty('--kit-shell-height', `${Math.max(80, lowerBoundary() - top - 12)}px`);
    };
    let measurementFrame = 0;
    const measurements = new ResizeObserver(() => {
      cancelAnimationFrame(measurementFrame);
      measurementFrame = requestAnimationFrame(measurePanel);
    });
    measurements.observe(app.querySelector('#timeline')!);
    measurements.observe(app);
    measurements.observe(app.querySelector('footer')!);
    const timelineVisibility = new MutationObserver(measurePanel);
    timelineVisibility.observe(app.querySelector('#timeline')!, { attributes: true, attributeFilter: ['hidden', 'style'] });
    window.addEventListener('resize', measurePanel);
    measurePanel();
    let lastGeneration = -1;
    const ready = () => {
      if (context.basemap.getState() !== 'ready') return;
      const generation = context.basemap.getGeneration();
      if (generation === lastGeneration) return;
      lastGeneration = generation;
      schedule();
    };
    const state = new MutationObserver(ready);
    state.observe(app, { attributes: true, attributeFilter: ['data-map-state'] });
    ready();
    return () => { markerObserver.disconnect(); markerCleanups.forEach(cleanup => cleanup()); cancelAnimationFrame(frame); state.disconnect(); measurements.disconnect(); timelineVisibility.disconnect(); cancelAnimationFrame(measurementFrame); window.removeEventListener('resize', measurePanel); sync.disconnect(); fitButton.removeEventListener('click', fit); fitButton.addEventListener('click', originalFit); context.basemap.fit = originalFit; close.remove(); nav.removeEventListener('change', change); shell.removeEventListener('keydown', keys); app.classList.remove('layout-app'); delete app.dataset.layoutReady; };
  },
} satisfies Extension;
