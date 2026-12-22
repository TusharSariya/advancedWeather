import type { Extension } from '../api';
import evidence from './evidence.json';
import './style.css';
export default {
  id: 'm3-observing', version: 1,
  activate(context) {
    return context.panel({ id: 'm3-observing', title: 'Observing methods', group: 'M3', mount(host) {
      const view = document.createElement('section');
      view.className = 'observing-panel';
      view.innerHTML = `<p class="eyebrow">M3 / OBSERVING LAB</p><h2>One sky. Three methods.</h2><p>Synthetic timing and optics fixtures • calculated Jupiter geometry. No measured forecast skill.</p>
      <label>Observing method<select data-method><option value="visual">Visual detection</option><option value="camera">Camera detail</option><option value="telescope">Telescope detail</option></select></label>
      <label>Illustrative town<select data-site><option value="stjohns">St. John’s</option><option value="whitbourne">Whitbourne</option></select></label>
      <label><input type="checkbox" data-delay> Delay setup</label><label><input type="checkbox" data-missing> Remove target track</label><label><input type="checkbox" data-feed> Unsupported seeing feed</label>
      <div data-results aria-live="polite"></div><details><summary>Coverage and limitations</summary><p>Real optical feed cadence, spatial coverage, local calibration, route access and full-session support remain unverified. No aggregate success percentage or source substitution. Aurora optical visibility is unknown for every method. Geometric altitude excludes terrain and refraction.</p><p>Evidence dated 2026-12-22. Fixtures are independent experiments on different dates; they are never joined into a trip recommendation.</p></details>`;
      host.append(view);
      const get = <T extends HTMLElement>(s: string) => view.querySelector<T>(s)!;
      const render = () => {
        const method = get<HTMLSelectElement>('[data-method]').value as 'visual'|'camera'|'telescope';
        const delayed = get<HTMLInputElement>('[data-delay]').checked;
        const rows = evidence.optics[delayed ? 'delayed':'ready'][method][get<HTMLInputElement>('[data-feed]').checked ? 'unsupported':'fixture'];
        const results = get('[data-results]'); results.replaceChildren();
        const card = (title: string, text: string) => { const article = document.createElement('article'); const h = document.createElement('h3'); h.textContent=title; const p=document.createElement('p'); p.textContent=text; article.append(h,p); results.append(article); };
        card('Method guidance: unknown', method === 'visual' ? 'Visual detection needs independent detection evidence. Clarity alone does not establish visibility.' : `${method} detail needs sharpness evidence. Focus, tracking and optics remain separate from atmospheric blur.`);
        for (const row of rows) card(row.record.field, `${row.indicator === null ? 'Unavailable' : `${row.indicator.value} ${row.record.units} (raw synthetic indicator)`}. ${row.reasons.join('; ')} ${row.explanation} Source: ${row.record.source}. Issue ${row.record.issueUtc}; complete receipt ${row.record.completeReceiptUtc}; support [${row.record.validFromUtc}, ${row.record.validUntilUtc}). Setup ${row.localTime} America/St_Johns.`);
        const aurora = evidence.aurora[delayed ? 'expired-end':'short-interval'];
        card('Aurora timing · separate January 10 fixture', `${aurora.result.arrivalSupport ? 'Timing supported only' : 'Unavailable'}: ${aurora.result.recheckReason}. Local visibility unknown. Source ${aurora.result.sourceId}; issue ${aurora.result.issueUtc}; complete receipt ${aurora.result.fullReceiptUtc}; target ${aurora.result.targetStartUtc} to ${aurora.result.targetEndUtc}; setup ${aurora.result.setupCompleteUtc}. All times UTC.`);
        const site = get<HTMLSelectElement>('[data-site]').value;
        const track = evidence.track.rows.find(r=>r.site === site && r.utc === (delayed ? '2026-12-23T06:00:00+00:00':'2026-12-23T03:30:00+00:00'))!;
        card('Jupiter · separate December 23 calculation', get<HTMLInputElement>('[data-missing]').checked ? 'Unavailable: missing track. Target-dependent guidance suppressed; independent optical readings remain visible.' : `${track.local} America/St_Johns; UTC ${track.utc}. Altitude ${track.altitude_deg.toFixed(2)}°; azimuth ${track.azimuth_deg.toFixed(2)}°. ${track.source}. Issue and receipt not applicable to analytic geometry. Position alone does not establish detection or detail.`);
      };
      view.addEventListener('change', render); render();
      return () => { view.removeEventListener('change', render); view.remove(); };
    }});
  }
} satisfies Extension;
