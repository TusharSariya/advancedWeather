import { LatestRequest, type Adapter, type Extension, type Selection } from '../api';
import { createTrackAdapter } from '../track';
import { panel, textElement } from '../kit/primitives';
import { project, trajectory, renderOverlays, type DomeRecord } from './geometry';
import './style.css';
export { project, trajectory, registerDomeOverlay } from './geometry';
export type { SelectedRay, DomeOverlay } from './geometry';
type DomeResult = { status: string; reason: string | null; record: DomeRecord | null };
let targetFactory: (fetcher: typeof fetch) => Adapter<DomeResult> = createTrackAdapter;
export function setDomeTargetAdapter(factory: typeof targetFactory) { targetFactory = factory; return () => { targetFactory = createTrackAdapter; }; }
const sites = ['st-johns', 'whitbourne'];
const times = Array.from({ length: 10 }, (_, i) => new Date(Date.UTC(2027, 0, 10, 0, i * 30)).toISOString());
export function createDomeAdapter(fetcher: typeof fetch = fetch): Adapter<{ current: (DomeRecord | null)[]; track: (DomeRecord | null)[] }> {
  const source = targetFactory(fetcher);
  return { id: 'dome', async load(selection, signal) {
    const get = async (s: Selection) => (await source.load(s, signal)).data.record;
    if (!sites.includes(selection.site ?? '') || !selection.validUTC) return { version: 1, selection, data: { current: [], track: [] } };
    const [current, track] = await Promise.all([
      Promise.all(sites.map(site => get({ ...selection, site }))),
      Promise.all(times.map(validUTC => get({ ...selection, validUTC }))),
    ]);
    return { version: 1, selection, data: { current, track } };
  }};
}
function svg<K extends keyof SVGElementTagNameMap>(tag: K, attrs: Record<string, string | number> = {}) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  return node;
}
export default { id: 'dome', version: 1, activate(context) {
  return context.panel({ id: 'dome', title: 'Sky dome', group: 'Sky', mount(host) {
    const view = panel('Sky dome', 'Angles are not observations. East is right; north is up. Radius is linear in altitude.');
    view.classList.add('dome');
    const status = textElement('p', ''); status.setAttribute('role', 'status');
    const output = textElement('div', '');
    const siteLabel = textElement('label', 'Trajectory site ');
    const siteSelect = document.createElement('select');
    siteSelect.setAttribute('aria-label', 'Dome trajectory site');
    siteSelect.add(new Option('Choose a supported site', ''));
    for (const site of sites) siteSelect.add(new Option(site, site));
    siteSelect.onchange = () => context.select({ site: siteSelect.value || null });
    siteLabel.append(siteSelect);
    view.append(siteLabel, status, output); host.append(view);
    const request = new LatestRequest(); let overlayCleanup = () => {};
    const stop = context.subscribe(selection => {
      overlayCleanup(); overlayCleanup = () => {}; output.replaceChildren();
      siteSelect.value = sites.includes(selection.site ?? '') ? selection.site! : '';
      status.textContent = !selection.site ? 'Choose a supported site.' : !sites.includes(selection.site) ? 'Unsupported pin; choose a supported site.' : 'Loading target angles…';
      let rendering = false;
      void request.load(createDomeAdapter(), { ...selection }, data => {
        rendering = true;
        status.textContent = `${selection.validUTC ?? 'Valid time unavailable'} · America/St_Johns: ${selection.validUTC ? new Date(selection.validUTC).toLocaleString('en-CA', { timeZone: 'America/St_Johns' }) : 'unknown'}. Release and historical availability unknown.`;
        const diagram = svg('svg', { viewBox: '0 0 340 340', role: 'img', 'aria-label': 'Sky dome: east right, north up. Equivalent angles in table below.' });
        for (const altitude of [0, 30, 60, 90]) {
          diagram.append(svg('circle', { cx: 170, cy: 170, r: 140 * (90 - altitude) / 90, class: 'dome-ring' }));
          const label = svg('text', { x: 174, y: 170 - 140 * (90 - altitude) / 90 + 14 }); label.textContent = `${altitude}°`; diagram.append(label);
        }
        for (const [label, x, y] of [['N',170,18],['E',326,174],['S',170,334],['W',14,174]] as const) {
          const text = svg('text', { x, y, 'text-anchor': 'middle' }); text.textContent = label; diagram.append(text);
        }
        diagram.append(svg('path', { d: trajectory(data.track), class: 'dome-track' }));
        const table = textElement('table', '');
        const caption = textElement('caption', `Current ${selection.target ?? 'jupiter'} angles · degrees clockwise from true north`); table.append(caption);
        const header = document.createElement('tr');
        for (const label of ['Site', 'Bearing', 'Altitude', 'State']) { const cell = textElement('th', label); cell.scope = 'col'; header.append(cell); }
        table.append(header);
        for (const [i, record] of data.current.entries()) {
          const row = document.createElement('tr');
          const button = textElement('button', sites[i]); button.type = 'button'; button.setAttribute('aria-pressed', String(selection.site === sites[i]));
          button.onclick = () => context.select({ site: sites[i] });
          const cell = document.createElement('td'); cell.append(button); row.append(cell);
          for (const text of [record?.azimuthDeg.toFixed(3) ?? 'Unknown', record?.altitudeDeg.toFixed(3) ?? 'Unknown', !record ? 'No exact sample' : record.altitudeDeg < 0 ? 'Below the horizon' : record.evidence === 'simulated' ? `Simulated: ${record.provenance ?? 'illustrative only'}` : 'Computed']) row.append(textElement('td', text));
          table.append(row);
          const point = record && project(record.azimuthDeg, record.altitudeDeg);
          if (point) { const mark = svg('circle', { ...{ cx: point.x, cy: point.y }, r: i ? 7 : 4, class: 'dome-marker', 'data-site': sites[i] }); const title = svg('title'); title.textContent = `${sites[i]}: ${record!.azimuthDeg}°, ${record!.altitudeDeg}°`; mark.append(title); diagram.append(mark); }
        }
        if (!data.current.some(Boolean)) status.textContent += !selection.site ? ' Choose a supported site; no current markers.' : !sites.includes(selection.site) ? ' Unsupported pin; choose a supported site. No current markers.' : ' No exact sample; no current markers.';
        const layer = svg('g'); diagram.append(layer);
        overlayCleanup = renderOverlays(layer, data.current.find(r => r?.site === selection.site) ?? null);
        const history = textElement('details', '');
        history.append(textElement('summary', 'Selected trajectory angle table'));
        const historyTable = textElement('table', '');
        const historyHeader = document.createElement('tr');
        for (const label of ['UTC', 'Bearing °', 'Altitude °']) { const cell = textElement('th', label); cell.scope = 'col'; historyHeader.append(cell); }
        historyTable.append(historyHeader);
        data.track.forEach((record, i) => { const row = document.createElement('tr'); for (const value of [times[i], record?.azimuthDeg.toFixed(3) ?? 'Unknown', record ? `${record.altitudeDeg.toFixed(3)}${record.altitudeDeg < 0 ? ' below horizon' : ''}` : 'Unknown']) row.append(textElement('td', value)); historyTable.append(row); });
        history.append(historyTable);
        output.append(diagram, table, history, textElement('p', `Trajectory: selected site, 30-minute ${data.track.some(r => r?.evidence === 'simulated') ? 'simulated examples' : data.track.some(r => r?.evidence === 'computed') ? 'retained computed NASA/JPL Horizons AIRLESS samples' : 'samples unavailable'}. Gaps are not interpolated. Use the site selector or table buttons, and map time controls for the current marker.`));
      }).catch(error => { output.replaceChildren(); status.textContent = rendering ? 'Dome rendering failed; angles unavailable.' : 'Track request failed; angles unavailable.'; context.report(error); });
    });
    return () => { siteSelect.onchange = null; stop(); request.dispose(); overlayCleanup(); view.remove(); };
  }});
}} satisfies Extension;
