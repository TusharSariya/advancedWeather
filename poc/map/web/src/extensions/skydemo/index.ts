import type { Cleanup, Extension } from '../api';
import { panel, textElement } from '../kit';
import { catalogue } from '../targets/catalogue';
import { lightAt, lightSummary } from '../light/model';
import dome from '../dome';
import contract from '../../frames/contract.json';
import { suppliedEvents, eventState, illustrativeWindow, localTime, skySelection } from './model';
import './style.css';
export * from './model';
export default { id: 'skydemo', version: 1, activate(context) {
  return context.panel({ id: 'skydemo', title: 'Sky event demonstration', group: 'Sky', mount(host) {
    const view = panel('Sky event demonstration', 'Computed Jupiter samples plus separate invented events, targets and Sun/Moon context. Not observations or visibility predictions.');
    view.classList.add('skydemo');
    const controls = textElement('div', '', 'skydemo-controls');
    const site = document.createElement('select'); site.setAttribute('aria-label', 'Sky demonstration site');
    for (const [id, name] of [['', 'Choose a site'], ['st-johns', 'St. John’s'], ['whitbourne', 'Whitbourne']]) site.add(new Option(name, id));
    const target = document.createElement('select'); target.setAttribute('aria-label', 'Sky demonstration target');
    for (const row of catalogue) target.add(new Option(`${row.name} · ${row.evidence} · ${row.id}`, row.id));
    const mode = document.createElement('select'); mode.setAttribute('aria-label', 'Event evidence example');
    for (const [id, name] of [['all', 'Supplied synthetic events'], ['missing', 'Missing crossing bracket'], ['outside', 'Transit outside coverage']]) mode.add(new Option(name, id));
    for (const [name, input] of [['Town', site], ['Target', target], ['Event evidence', mode]] as const) {
      const label = textElement('label', name); label.append(input); controls.append(label);
    }
    const current = textElement('p', ''); current.setAttribute('role', 'status');
    const light = textElement('p', '');
    const interval = textElement('p', '');
    const events = textElement('ul', '');
    const buttons = suppliedEvents.map(event => {
      const li = textElement('li', ''); const button = textElement('button', ''); button.type = 'button';
      button.onclick = () => {
        const index = contract.frames.findIndex(frame => Date.parse(frame.valid_utc) === Date.parse(event.utc));
        if (index >= 0) context.controls.clock.seek(index);
      };
      li.append(button); events.append(li); return button;
    });
    const render = () => {
      const selection = skySelection(context.getSelection());
      site.value = selection.site ?? ''; target.value = selection.target;
      current.textContent = `${selection.site ?? 'No site'} · ${selection.target} · ${selection.validUTC ? localTime(selection.validUTC) : 'Unavailable'} America/St_Johns · UTC ${selection.validUTC ?? 'unknown'}. Release and actual availability unknown.`;
      const sample = lightAt(selection.site, selection.validUTC);
      light.textContent = sample ? `Simulated Sun/Moon: ${lightSummary(sample)} · Sun ${sample.solarAltitudeDeg}° · Moon ${sample.lunarAltitudeDeg}°` : 'Sun/Moon unavailable: choose a supported town and exact 30-minute frame.';
      interval.textContent = illustrativeWindow(mode.value === 'missing');
      buttons.forEach((button, i) => {
        const event = suppliedEvents[i];
        const utc = mode.value === 'missing' && i === 0 ? null : mode.value === 'outside' && i === 1 ? '2027-01-10T05:30:00Z' : event.utc;
        const state = eventState(utc);
        button.textContent = `${event.name} · ${utc ? localTime(utc) : 'unknown time'} · ${state}`;
        button.disabled = state !== 'Supplied simulated event';
      });
    };
    site.onchange = () => context.select({ site: site.value || null });
    target.onchange = () => context.select({ target: target.value }); mode.onchange = render;
    view.append(controls, current, light, textElement('h3', 'Separate synthetic event exercise'),
      textElement('p', 'These supplied times describe an invented track, independent of the selected object and town. The highest retained sample is not meridian transit.'), events, interval);
    const domeHost = textElement('div', ''); view.append(domeHost); host.append(view);
    const cleanups: Cleanup[] = [];
    dome.activate({ ...context, panel(p) { const cleanup = p.mount(domeHost); if (cleanup) cleanups.push(cleanup); return () => {}; } });
    const stop = context.subscribe(render);
    return () => { stop(); cleanups.forEach(cleanup => cleanup()); site.onchange = target.onchange = mode.onchange = null; buttons.forEach(button => button.onclick = null); view.remove(); };
  }});
}} satisfies Extension;
