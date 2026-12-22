import type { Extension } from '../api';
import { panel, statusRow, textElement } from '../kit/primitives';
import { lightAt, lightSummary, syntheticTrack, twilight, horizon } from './model';
import './light.css';
export * from './model';
const local = (utc: string) => new Date(utc).toLocaleString('en-CA', { timeZone: 'America/St_Johns' });
export default {
  id: 'light', version: 1,
  activate(context) {
    return context.panel({ id: 'light', title: 'Sun & Moon', group: 'Sky', mount(host) {
      const view = panel('Sun & Moon', 'Simulated Sun and Moon tracks · invented AIRLESS angles, clockwise from true north. Not observations, retained Horizons samples or sky brightness estimates.');
      view.classList.add('light-panel');
      const output = textElement('div', '');
      output.setAttribute('aria-live', 'polite');
      const label = textElement('label', 'Missing evidence example ');
      const mode = document.createElement('select');
      mode.setAttribute('aria-label', 'Missing evidence example');
      for (const [value, name] of [['all', 'All synthetic evidence'], ['moon', 'Withhold lunar altitude'], ['sun', 'Withhold solar altitude']]) {
        const option = textElement('option', name); option.value = value; mode.append(option);
      }
      label.append(mode);
      const siteLabel = textElement('label', 'Illustrative site ');
      const site = document.createElement('select');
      site.setAttribute('aria-label', 'Light illustrative site');
      for (const [value, name] of [['', 'Choose a site'], ['st-johns', 'St John’s (illustrative)'], ['whitbourne', 'Whitbourne (illustrative)']]) {
        const option = textElement('option', name); option.value = value; site.append(option);
      }
      siteLabel.append(site);
      const chooseSite = () => context.select({ site: site.value || null });
      site.addEventListener('change', chooseSite);
      const strip = textElement('div', '', 'light-strip');
      strip.tabIndex = 0; strip.setAttribute('role', 'region'); strip.setAttribute('aria-label', 'Synthetic time strip');
      const table = document.createElement('table');
      table.innerHTML = '<caption>Synthetic tracks · 30-minute samples · America/St_Johns</caption><thead><tr><th scope="col">Local time</th><th scope="col">Sun altitude / azimuth °</th><th scope="col">Moon altitude / azimuth °</th></tr></thead>';
      const body = document.createElement('tbody');
      table.append(body); strip.append(table);
      const render = () => {
        const selection = context.getSelection();
        const sample = lightAt(selection.site, selection.validUTC);
        site.value = selection.site ?? '';
        output.replaceChildren();
        body.replaceChildren();
        strip.hidden = !sample;
        if (sample) for (const row of syntheticTrack) {
          const tr = document.createElement('tr');
          for (const value of [local(row.validUTC), `${mode.value === 'sun' ? 'Unknown' : row.solarAltitudeDeg?.toFixed(1)} / ${row.solarAzimuthDeg}`, `${mode.value === 'moon' ? 'Unknown' : row.lunarAltitudeDeg} / ${row.lunarAzimuthDeg}`]) tr.append(textElement('td', value));
          body.append(tr);
        }
        if (!sample) {
          output.append(statusRow('unknown', 'Light context unavailable', 'Choose St John’s or Whitbourne and an exact 30-minute sample from 00:00–04:30Z on 10 January 2027. No interpolation at 15 minutes.'));
          return;
        }
        const row = { ...sample, solarAltitudeDeg: mode.value === 'sun' ? null : sample.solarAltitudeDeg, lunarAltitudeDeg: mode.value === 'moon' ? null : sample.lunarAltitudeDeg };
        output.append(textElement('p', `${selection.site} · ${local(row.validUTC)} America/St_Johns · ${row.validUTC}`),
          statusRow('simulated', 'Summary', lightSummary(row)),
          statusRow(row.solarAltitudeDeg === null ? 'unknown' : 'simulated', 'Sun', row.solarAltitudeDeg === null ? null : `${row.solarAltitudeDeg.toFixed(1)}° altitude · ${row.solarAzimuthDeg}° azimuth · ${twilight(row.solarAltitudeDeg)}`),
          statusRow(row.lunarAltitudeDeg === null ? 'unknown' : 'simulated', 'Moon horizon', `${horizon(row.lunarAltitudeDeg)} · ${row.lunarAltitudeDeg ?? 'unknown'}° altitude · ${row.lunarAzimuthDeg}° azimuth`),
          statusRow('simulated', 'Moon illumination', `${row.illuminatedFraction * 100}%`));
      };
      mode.addEventListener('change', render);
      view.append(siteLabel, label, output, strip, textElement('p', 'Boundary ownership: day ≥0°; civil [−6°,0°); nautical [−12°,−6°); astronomical twilight [−18°,−12°); night <−18°. Release and actual availability unknown.'));
      host.append(view); render();
      const stop = context.subscribe(render);
      return () => { stop(); site.removeEventListener('change', chooseSite); mode.removeEventListener('change', render); view.remove(); };
    }});
  },
} satisfies Extension;
