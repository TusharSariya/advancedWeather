import type { Extension } from '../api';
import './style.css';
export default {
  id: 'm4-sky', version: 1,
  activate(context) {
    return context.panel({ id: 'm4-sky', title: 'Dated sky geometry', group: 'M4', mount(host) {
      host.classList.add('m4-sky');
      host.innerHTML = `<h2>Dated sky geometry</h2><p>Retained calculated positions · NASA/JPL Horizons. No live requests.</p>
      <label>Date and time (UTC)<input type="datetime-local" step="1800" value="2027-01-10T00:00"></label>
      <button type="button" data-m3>M3 reference time</button><button type="button" data-track>Retained track start</button>
      <p data-local></p><div data-results aria-live="polite"></div>
      <p>Sun, Moon, eclipses, showers, minor planets, occultations, Gaia/SIMBAD targets and satellite elements: unavailable. No qualified retained samples; stale elements cannot establish current positions.</p>
      <p>Airless topocentric angles; true north clockwise. Assumed ellipsoid height 50 m. No terrain, visibility or probability claim. Exact half-hour samples only; no interpolation.</p>
      <a href="https://github.com/TusharSariya/advancedWeather/blob/acaae221c1fb9b458aac3ce97b2600dd625a6e80/docs/experiments/18-jupiter-track/README.md">Dated source and comparison evidence (#18)</a>
      <a href="https://ssd.jpl.nasa.gov/horizons/manual.html">Horizons reference manual</a>`;
      const input = host.querySelector('input')!;
      let generation = 0;
      let controller: AbortController | undefined;
      async function render() {
        const current = ++generation;
        controller?.abort(); controller = new AbortController();
        const results = host.querySelector<HTMLElement>('[data-results]')!;
        if (!input.value) { results.textContent = 'Select a valid UTC date and time.'; return; }
        const valid = new Date(input.value + 'Z').toISOString();
        host.querySelector('[data-local]')!.textContent = new Intl.DateTimeFormat('en-CA', {timeZone: 'America/St_Johns', dateStyle: 'medium', timeStyle: 'long'}).format(new Date(valid)) + ' · America/St_Johns';
        results.textContent = 'Loading retained samples…';
        try {
          const rows = await Promise.all(['st-johns','whitbourne'].map(async site => {
            const response = await fetch(`/api/extensions/v1/m4_sky/sample?site=${site}&validUTC=${encodeURIComponent(valid)}`, {signal: controller!.signal});
            if (!response.ok) throw Error('Retained input unavailable');
            return {site, ...await response.json()};
          }));
          if (current !== generation) return;
          results.replaceChildren(...rows.map(row => {
            const p = document.createElement('p');
            const r = row.record;
            p.textContent = `${row.site}: ` + (r ? `Jupiter azimuth ${r.azimuthDeg.toFixed(3)}°, elevation ${r.altitudeDeg.toFixed(3)}°. UTC ${r.validUTC}. Source receipt ${r.receivedUTC}; release and first availability unknown. Horizons ${r.sourceVersion}, ${r.model}. Cache ${row.cacheHit ? 'reused' : 'local import'}.` : `Unavailable: ${row.reason}.`);
            return p;
          }));
        } catch { if (current === generation) results.textContent = 'Retained geometry unavailable. No remote fallback.'; }
      }
      input.onchange = render;
      host.querySelector<HTMLButtonElement>('[data-m3]')!.onclick = () => {input.value = '2026-12-23T01:00'; void render();};
      host.querySelector<HTMLButtonElement>('[data-track]')!.onclick = () => {input.value = '2027-01-10T00:00'; void render();};
      void render();
      return () => {generation++; controller?.abort(); host.classList.remove('m4-sky');};
    }});
  }
} satisfies Extension;
