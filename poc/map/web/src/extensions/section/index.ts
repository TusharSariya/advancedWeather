import type { Extension } from '../api';
import { panel, textElement, statusRow } from '../kit/primitives';
import { ridgeGrid, sectionSelection, solveSection } from './model';
import './section.css';
export * from './model';
export default {
  id: 'section', version: 1,
  activate(context) {
    return context.panel({ id: 'section', title: 'Terrain section', group: 'Terrain', mount(host) {
      const view = panel('Explore instrument height', 'SIMULATED · Local ridge experiment. This grid is independent of map pins, saved PVGIS angles and the 50 m ellipsoid assumption. Actual clearance is unknown.');
      view.classList.add('section-panel');
      const controls = textElement('div', '', 'section-controls');
      const inputs: HTMLInputElement[] = [];
      for (const [key, title, min, max, step] of [
        ['instrumentHeightM', 'Instrument height above ground (m)', '0', '10', '0.1'],
        ['bearingDeg', 'Bearing clockwise from north (°)', '0', '360', '1'],
        ['rangeM', 'Ray distance (m)', '0', '200', '10'],
      ] as const) {
        const label = textElement('label', title);
        const input = document.createElement('input'); input.type = 'number'; input.min = min; input.max = max; input.step = step;
        input.value = String(sectionSelection.get()[key]); input.dataset.parameter = key;
        input.addEventListener('input', () => sectionSelection.set({ [key]: input.validity.valid ? input.valueAsNumber : NaN }));
        inputs.push(input); label.append(input); controls.append(label);
      }
      const result = textElement('div', ''); result.setAttribute('aria-live', 'polite');
      const chart = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); chart.setAttribute('viewBox', '0 0 400 180'); chart.setAttribute('role', 'img'); chart.setAttribute('aria-label', 'Synthetic elevation versus distance; numeric samples follow');
      const details = document.createElement('details'); details.append(textElement('summary', 'Distance and elevation samples'));
      const samples = textElement('p', ''); details.append(samples);
      const time = textElement('p', '', 'section-context');
      const render = () => {
        const ray = sectionSelection.get(); const solved = solveSection(ridgeGrid, ray);
        result.replaceChildren(); chart.replaceChildren(); samples.textContent = ''; chart.style.display = solved.status === 'computed' ? '' : 'none';
        if (solved.status === 'unknown') { result.append(statusRow('unknown', 'Section unavailable', solved.reason)); return; }
        result.append(statusRow('computed', 'Highest sampled angle', `${solved.highest.angleDeg.toFixed(2)}° at ${solved.highest.distanceM} m`));
        const line = document.createElementNS(chart.namespaceURI, 'polyline');
        line.setAttribute('points', [{ distanceM: 0, elevationM: solved.groundM }, ...solved.samples].map(s => `${20 + s.distanceM / ray.rangeM * 360},${145 - s.elevationM * 8}`).join(' '));
        line.setAttribute('fill', 'none'); line.setAttribute('stroke', 'currentColor'); line.setAttribute('stroke-width', '3'); chart.append(line);
        for (const [x, y, text] of [[20, 170, '0 m'], [320, 170, `${ray.rangeM} m`], [20, 20, 'Elevation (m) · ridge 11 m']] as const) {
          const label = document.createElementNS(chart.namespaceURI, 'text'); label.setAttribute('x', String(x)); label.setAttribute('y', String(y)); label.textContent = text; chart.append(label);
        }
        samples.textContent = `Instrument ${solved.instrumentM.toFixed(1)} m in ${ray.datum}. ` + solved.samples.map(s => `${s.distanceM} m: ${s.elevationM} m`).join('; ');
      };
      view.append(controls, result, chart, details, time, textElement('p', 'Nearest-cell sampling · 10 m spacing · no curvature, refraction, trees or buildings. Missing cells invalidate the whole ray. No release or availability time: invented static terrain.'));
      host.append(view);
      const stopRay = sectionSelection.subscribe(render);
      const stopContext = context.subscribe(selection => { time.textContent = `Map context: ${selection.site ?? 'no site'} · ${selection.validUTC ?? selection.frameStatus}. Static synthetic experiment; no site clearance inferred.`; });
      return () => { stopRay(); stopContext(); view.remove(); };
    }});
  },
} satisfies Extension;
