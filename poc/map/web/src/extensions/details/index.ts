import { LatestRequest, type Extension } from '../api';
import { panel, textElement as el } from '../kit/primitives';
import { examples, sessionPins } from '../pins/store';
import { localTime } from '../profiles/model';
import { createDetailsAdapter } from './adapter';
import './style.css';
export { createDetailsAdapter } from './adapter';
export type { SiteDetails } from './adapter';
export default { id: 'details', version: 1, activate(context) {
  return context.panel({ id: 'details', title: 'Site details', group: 'Sites', mount(host) {
    const root = panel('Site details', 'An exploratory site snapshot. Simulated weather and computed geometry are not observations or a visibility forecast.');
    root.classList.add('site-details');
    const select = el('select', ''); select.setAttribute('aria-label', 'Detail site');
    const label = el('label', 'Inspect location '); label.append(select);
    const status = el('p', ''); status.setAttribute('role', 'status');
    const output = el('article', '');
    const footer = el('nav', '');
    for (const [id, name] of [['pins', 'Session pins'], ['profiles', 'Time & altitude'], ['targets', 'Target catalogue'], ['terraindemo', 'Terrain comparison'], ['access', 'Access details'], ['evidence', 'Origin & limits']]) {
      const b = el('button', name); b.type = 'button'; b.onclick = () => context.openPanel(id); footer.append(b);
    }
    root.append(label, status, output, footer); host.append(root);
    const request = new LatestRequest(), adapter = createDetailsAdapter();
    const choices = () => {
      const pins = new Map([...examples, ...sessionPins.snapshot().pins].map(p => [p.id, p]));
      select.replaceChildren(new Option('Choose a site', ''), ...Array.from(pins.values(), p => new Option(p.name, p.id)));
      select.value = context.getSelection().site ?? '';
    };
    select.onchange = () => {
      const id = select.value;
      const example = examples.find(p => p.id === id);
      if (example) sessionPins.add(example.coordinates);
      else sessionPins.select(id || null);
      context.select({ site: id || null });
    };
    const render = () => {
      choices();
      const s = { ...context.getSelection() };
      output.replaceChildren();
      status.textContent = `${s.site ?? 'No site'} · Loading snapshot…`;
      void request.load(adapter, s, d => {
        status.textContent = `${d.pin?.name ?? d.key.site ?? 'No site'} · ${d.key.validUTC ? localTime(d.key.validUTC) : 'Time unavailable'} America/St_Johns`;
        const dl = el('dl', '');
        const row = (name: string, value: string) => dl.append(el('dt', name), el('dd', value));
        const n = (v: number | null | undefined) => v == null ? 'unknown' : v.toFixed(1);
        row('Position alias', d.pin ? `${d.pin.name} · ${d.pin.coordinates.join(', ')} (longitude, latitude) · ${d.pin.coverage}` : 'Unknown selection');
        row('Selection', `${d.key.scene} · ${d.key.scenario} · ${d.key.source}`);
        row('Valid UTC / cutoff', `${d.key.validUTC ?? 'unknown'} / ${d.key.cutoff}`);
        row('Release / actual availability', 'Unknown / unknown. Excluded from frozen decisions.');
        const point = d.profile?.series[d.profile.frame];
        row('Cloud · simulated', `${n(point?.values.cloud_total)}${point?.values.cloud_total == null ? '' : '%'}`);
        row('Fog · simulated', String(d.evidence[0]?.value ?? d.evidence[0]?.missingReason ?? 'unknown'));
        row('Vertical cloud profile · simulated', d.profile?.levels.map(l => `${l.height} m AGL: ${n(l.point?.values.cloud_total)}${l.point?.values.cloud_total == null ? '' : '%'}`).join('; ') ?? 'Unavailable');
        row(`${d.sky.target} direction`, d.target.status === 'ready' ? `${n(d.target.record.altitudeDeg)}° up · ${n(d.target.record.azimuthDeg)}° true-north azimuth · ${d.target.record.evidence} AIRLESS` : d.target.reason);
        row('Terrain-only margin · computed', `${n(d.terrain.margin)}° · coarse PVGIS terrain. Height compatibility unverified.`);
        row('Local obstacles', 'Simulated layers only; real buildings, vegetation and glare unknown.');
        row('Real access / clearance', 'Unknown / unknown');
        if (d.errors.length) row('Data errors', d.errors.join('; '));
        output.replaceChildren(el('h3', d.pin?.name ?? 'Unsupported location'), dl);
      }).catch(() => { output.replaceChildren(); status.textContent = 'Site snapshot unavailable: local request failed.'; });
    };
    const stopPins = sessionPins.subscribe(choices);
    const stop = context.subscribe(render);
    return () => { request.dispose(); stop(); stopPins(); select.onchange = null; root.remove(); };
  }});
}} satisfies Extension;
