import type { Extension } from '../api';
import { providerClock, local } from '../m3-clock/model';
import './style.css';
export default {
  id: 'm4-source-17', version: 1,
  activate(context) {
    return context.panel({id: 'm4-source-17', title: 'Time and reference frame', group: 'M4', mount(host) {
      host.classList.add('m4-source-17');
      host.innerHTML = `<h2>Time and reference frame</h2><p>Jupiter · retained NASA/JPL Horizons calculations. Reference documentation is not a live data feed.</p>
      <button data-back>Source catalogue</button><button data-sky>Dated sky geometry</button>
      <label>Illustrative observer<select data-site><option value="st-johns">St. John’s · 47.56, −52.71</option><option value="whitbourne">Whitbourne · 47.42, −53.55</option></select></label>
      <label>Position instant (UTC)<input type="datetime-local" step="1800" value="2027-01-10T00:00"></label>
      <button data-track>Retained track start</button><button data-forecast>Use forecast time</button><p data-clock></p>
      <div data-result role="status"></div>
      <h3>How to read these positions</h3><p>Reference frame: apparent topocentric azimuth and elevation. Azimuth is clockwise from true north; elevation is above the mathematical local horizon. AIRLESS excludes atmospheric refraction. The 50 m ellipsoid height is assumed, not surveyed ground height. No terrain clearance or visibility claim.</p>
      <p>Supplied positions are retained provider calculations, not observations. Local display converts UTC to America/St_Johns only; this panel does not recompute angles or apply Earth-orientation corrections.</p>
      <details><summary>Time scales and orientation provenance</summary><p>Retained #18 request: Horizons UT after 1962 represents UTC. Future conversions hold the last known leap second constant. Do not reinterpret these keys as TT, TDB or UT1.</p>
      <p>Retained response documentation identifies eop.261218.p270316: observations through 2026-12-18; predictions through 2027-03-15. These are provider-reported inputs, not a locally supplied IERS table.</p>
      <p>Local IERS table version, UT1−UTC, polar-motion corrections and leap-second table: unavailable. Independent correction precision: unknown. No correction is silently applied; displayed decimal places do not establish accuracy.</p></details>
      <h3>References</h3><p>Timeless explanatory references, reviewed in the retained research on 2026-12-21. Opening a link leaves the local evidence viewer.</p>
      <a href="https://ssd.jpl.nasa.gov/horizons/manual.html">Horizons reference manual</a>
      <a href="https://docs.astropy.org/en/stable/utils/iers.html">Astropy IERS guide</a>
      <a href="https://github.com/TusharSariya/advancedWeather/blob/acaae221c1fb9b458aac3ce97b2600dd625a6e80/docs/experiments/18-jupiter-track/README.md">Retained #18 configuration and limitations</a>
      <p>If a reference is unavailable, no substitute correction is inferred. A permitted versioned IERS table with receipt, coverage, units and prediction flags is required before local Earth-orientation calculations.</p>`;
      const input = host.querySelector('input')!, site = host.querySelector('select')!;
      const result = host.querySelector<HTMLElement>('[data-result]')!;
      let generation = 0, controller: AbortController | undefined;
      async function render() {
        const current = ++generation; controller?.abort(); controller = new AbortController();
        result.textContent = 'Loading retained position…';
        const date = new Date(input.value + 'Z');
        if (!input.value || !Number.isFinite(date.getTime())) { result.textContent = 'Select a valid UTC instant.'; return; }
        const valid = date.toISOString().replace('.000Z','Z'), selected = site.value;
        try {
          const response = await fetch(`/api/extensions/v1/m4_sky/sample?${new URLSearchParams({site:selected,validUTC:valid})}`, {signal:controller.signal});
          if (!response.ok) throw Error();
          const data = await response.json();
          if (current !== generation) return;
          const r = data.record;
          if (!r && data.status === 'unavailable') { result.textContent = `Unavailable at ${valid}: no exact retained sample. Coverage is 2027-01-10 00:00–05:00 UTC, half-hour samples only. No interpolation or remote fallback.`; return; }
          if (data.status !== 'ready' || !r || r.site !== selected || r.validUTC !== valid || r.target !== 'jupiter' || r.evidence !== 'computed' || r.convention !== 'true-north-clockwise;topocentric;AIRLESS' || r.assumedElevationM !== 50 || !Number.isFinite(r.azimuthDeg) || r.azimuthDeg < 0 || r.azimuthDeg >= 360 || !Number.isFinite(r.altitudeDeg) || Math.abs(r.altitudeDeg) > 90 || !Number.isFinite(Date.parse(r.receivedUTC))) throw Error();
          result.textContent = `Jupiter: azimuth ${r.azimuthDeg.toFixed(3)}°, elevation ${r.altitudeDeg.toFixed(3)}°. Valid UTC ${valid}; local ${local(valid)} · America/St_Johns. NASA/JPL Horizons API ${r.sourceVersion}, model ${r.model}. Receipt ${r.receivedUTC}; receipt age ${Math.max(0,(Date.now()-Date.parse(r.receivedUTC))/86400000).toFixed(1)} days. Release and first availability unknown; forecast initialization not applicable. ${data.cacheHit ? 'Local cache reused' : 'Bundled local evidence'}. Independent precision unknown.`;
        } catch { if (current === generation) result.textContent = 'Retained position unavailable or mismatched. Previous values cleared; no remote fallback.'; }
      }
      site.value = context.getSelection().site === 'whitbourne' ? 'whitbourne' : 'st-johns';
      let lastSite = context.getSelection().site;
      const offSite = context.subscribe(s => { if (s.site !== lastSite) {lastSite = s.site; if (s.site === 'st-johns' || s.site === 'whitbourne') {site.value=s.site; void render();}} });
      const offClock = providerClock.subscribe(s => {host.querySelector('[data-clock]')!.textContent = `Map forecast UTC: ${s.validUtc || 'unavailable'}. Position instant is inspected separately; changing it does not move the forecast.`;});
      host.querySelector<HTMLButtonElement>('[data-forecast]')!.onclick = () => {input.value = providerClock.state?.validUtc?.slice(0,16) ?? ''; void render();};
      host.querySelector<HTMLButtonElement>('[data-track]')!.onclick = () => {input.value='2027-01-10T00:00'; void render();};
      host.querySelector<HTMLButtonElement>('[data-back]')!.onclick = () => context.openPanel('m4-api');
      host.querySelector<HTMLButtonElement>('[data-sky]')!.onclick = () => context.openPanel('m4-sky');
      input.onchange = render; site.onchange = () => {context.select({site:site.value}); void render();};
      void render();
      return () => {generation++; controller?.abort(); offSite(); offClock(); host.classList.remove('m4-source-17');};
    }});
  }
} satisfies Extension;
