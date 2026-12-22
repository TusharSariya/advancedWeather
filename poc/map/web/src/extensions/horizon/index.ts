import type { Extension } from '../api';
import { panel, textElement } from '../kit';
import { getProfile, getComparison } from './model';
import './style.css';
export { getProfile, samplePair, getComparison, normalize } from './model';
export default {
  id: 'horizon', version: 1,
  activate(context) {
    return context.panel({ id: 'horizon', title: 'Terrain horizon', group: 'Terrain', mount(host) {
      const view = panel('Terrain horizon', 'Retained PVGIS DEM geometry · not observed clearance');
      view.classList.add('horizon-view');
      host.append(view);
      const body = document.createElement('div'); view.append(body);
      return context.subscribe(selection => {
        body.replaceChildren();
        try {
          const profile = getProfile(selection.site);
          if (!profile) { body.append(textElement('p', 'Unknown horizon: select St. John’s or Whitbourne using the map controls. Unsupported pins have no profile.')); return; }
          body.append(textElement('p', `${selection.site === 'st-johns' ? 'St. John’s' : 'Whitbourne'} · ${profile.latitude}°, ${profile.longitude}° · 48 distinct bearings at 7.5° spacing.`));

          const ns = 'http://www.w3.org/2000/svg';
          const svg = document.createElementNS(ns, 'svg');
          svg.setAttribute('viewBox', '0 0 420 170'); svg.setAttribute('role', 'img');
          svg.setAttribute('aria-label', 'Terrain altitude in degrees versus bearing clockwise from true north. Exact values follow in the table.');
          const points = [...profile.samples, { ...profile.samples[0], bearing: 360 }];
          for (let i = 1; i < points.length; i++) {
            const a = points[i - 1], b = points[i];
            if (a.altitude === null || b.altitude === null) continue;
            const line = document.createElementNS(ns, 'line');
            for (const [k, v] of Object.entries({ x1: 30 + a.bearing, x2: 30 + b.bearing, y1: 130 - a.altitude * 8, y2: 130 - b.altitude * 8 })) line.setAttribute(k, String(v));
            line.setAttribute('stroke', 'currentColor'); line.setAttribute('stroke-width', '2'); svg.append(line);
          }
          for (const [x, y, label] of [[30,150,'N 0°'],[120,150,'E 90°'],[210,150,'S 180°'],[300,150,'W 270°'],[375,150,'N'],[0,130,'0°'],[0,50,'10°']] as const) {
            const text = document.createElementNS(ns, 'text'); text.setAttribute('x', String(x)); text.setAttribute('y', String(y)); text.textContent = label; svg.append(text);
          }
          body.append(svg);
          body.append(textElement('p', `PVGIS / European Commission JRC. Terrain elevation ${profile.terrainElevationM} m; vertical datum unknown. The track’s assumed 50 m ellipsoid height is not this terrain reference. Local obstructions, access and actual clearance remain unknown.`));
          const row = getComparison(selection.site, selection.validUTC, selection.target);
          body.append(textElement('p', row ? `Computed Jupiter reference comparison at ${selection.validUTC}: terrain ${row.interpolated_terrain_deg.toFixed(2)}°. Actual clearance: unknown.` : 'Computed Jupiter reference comparison unavailable for this target or active valid time. Static terrain profile remains available.'));
          body.append(textElement('p', 'Source received 21 December 2026; release and actual availability unknown. No historical availability claim. Lines join coarse samples, not measured intermediate terrain. Missing sectors are gaps, never zero.'));
          const wrap = document.createElement('div'); wrap.className = 'horizon-table'; wrap.tabIndex = 0; wrap.setAttribute('role','region'); wrap.setAttribute('aria-label','Terrain samples');
          const table = document.createElement('table'); table.innerHTML = '<caption>True north clockwise · repeated north endpoint omitted</caption><thead><tr><th scope="col">Bearing °</th><th scope="col">Terrain °</th></tr></thead>';
          const tbody = document.createElement('tbody');
          for (const sample of profile.samples) {
            const tr = document.createElement('tr'); const th = document.createElement('th'); th.scope = 'row'; th.textContent = String(sample.bearing);
            const td = document.createElement('td'); td.textContent = sample.altitude === null ? 'Unknown · missing' : String(sample.altitude); tr.append(th, td); tbody.append(tr);
          }
          table.append(tbody); wrap.append(table); body.append(wrap);
        } catch { body.replaceChildren(textElement('p', 'Terrain data failed validation. No profile or clearance available.')); }
      });
    }});
  },
} satisfies Extension;
