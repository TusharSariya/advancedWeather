import type { Extension } from '../api';
import { panel, textElement } from '../kit';
import { getComparison, getProfile } from '../horizon/model';
import { sectors, evaluateSectors } from './model';
import './style.css';
export { sectors, evaluateSector, evaluateSectors } from './model';
export type { Sector } from './model';
export default {
  id: 'obstacles', version: 1,
  activate(context) {
    return context.panel({ id: 'obstacles', title: 'Obstacles & glare', group: 'Terrain', mount(host) {
      const view = panel('Obstacles & glare', 'Synthetic sectors · computed experiments, not observations');
      view.classList.add('obstacles-view'); host.append(view);
      const enabled = new Set(sectors.map(s => s.id));
      const controls = document.createElement('fieldset');
      controls.append(textElement('legend', 'Independent overlays'));
      for (const sector of sectors) {
        const label = document.createElement('label');
        const input = document.createElement('input'); input.type = 'checkbox'; input.checked = true; input.value = sector.id;
        label.append(input, document.createTextNode(sector.id)); controls.append(label);
      }
      const body = document.createElement('div'); body.setAttribute('aria-live', 'polite');
      view.append(controls, body, textElement('p', '#20 surface samples cannot identify a building from an isolated height difference or establish canopy extent. Lighting is independent of obstruction; no light-strength to sky-brightness conversion. Actual clearance remains unknown. The 50 m ellipsoid track assumption is not the terrain reference.'));
      function render() {
        body.replaceChildren();
        const selection = context.getSelection();
        try {
          const profile = getProfile(selection.site);
          if (!profile) { body.append(textElement('p', 'Unknown: select St. John’s or Whitbourne. Unsupported pins have no sectors.')); return; }
          const row = getComparison(selection.site, selection.validUTC, selection.target);
          body.append(textElement('p', `${selection.site} · ${selection.validUTC ?? 'valid time unavailable'} · Jupiter reference. ${row ? `Bearing ${Number(row.azimuth_deg).toFixed(1)}°, altitude ${Number(row.elevation_deg).toFixed(1)}°; retained coarse terrain ${row.interpolated_terrain_deg.toFixed(1)}°.` : 'Target geometry unavailable; no stale comparison.'}`));
          const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); svg.setAttribute('viewBox', '0 0 360 110'); svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', 'Separate synthetic sectors on true north clockwise bearing axis, 0 to 360 degrees. Details below.');
          sectors.forEach((s, i) => {
            if (!enabled.has(s.id) || s.start === null || s.end === null) return;
            const rect = document.createElementNS(svg.namespaceURI, 'rect');
            for (const [key, value] of Object.entries({ x: s.start, y: 10 + i * 30, width: s.end - s.start, height: 20 })) rect.setAttribute(key, String(value));
            rect.setAttribute('fill', s.kind === 'light' ? '#dba841' : '#709eaa'); svg.append(rect);
          });
          body.append(svg, textElement('p', 'Bearing axis: N 0° · E 90° · S 180° · W 270° · 360° N. Separate rows: building, vegetation, light. Unknown canopy extent is not drawn.'));
          const results = evaluateSectors(row ? Number(row.azimuth_deg) : null, row ? Number(row.elevation_deg) : null, [...enabled]);
          if (!results.length) body.append(textElement('p', 'No experimental sectors enabled. Actual clearance unknown.'));
          for (const result of results) {
            const s = sectors.find(s => s.id === result.id)!;
            body.append(textElement('p', `${s.id}: ${s.start ?? 'unknown'}°–${s.end ?? 'unknown'}°; ${s.kind === 'light' ? 'no obstruction height' : `height ${s.height ?? 'unknown'}°`}. Geometry: ${result.geometry}. Glare: ${result.glare}. ${s.provenance}.`));
          }
        } catch { body.append(textElement('p', 'Data validation failed. Geometry unknown.')); }
      }
      const change = (event: Event) => { const input = event.target as HTMLInputElement; input.checked ? enabled.add(input.value) : enabled.delete(input.value); render(); };
      controls.addEventListener('change', change);
      const unsubscribe = context.subscribe(render);
      return () => { unsubscribe(); controls.removeEventListener('change', change); };
    }});
  },
} satisfies Extension;
