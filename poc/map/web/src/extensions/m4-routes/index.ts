import { providerClock } from '../m3-clock/model';
import type { Extension } from '../api';
export default { id: 'm4-routes', version: 1, activate(context) {
  return context.panel({ id: 'm4-routes', title: 'Routes and access', group: 'Trip', mount(host) {
    const root = document.createElement('section');
    root.innerHTML = `<h2>Routes and access</h2><p>Public illustrative anchors: St. John’s (47.56, −52.71) and Whitbourne (47.42, −53.55). Real access remains unknown.</p><p>Fictional durations at the selected provider hour. No route safety or forecast skill claim.</p><label>Evidence case <select><option value="missing">Missing permission</option><option value="stale">Stale evidence</option><option value="malformed">Malformed evidence</option><option value="gate">Fictional gate closes before exit</option><option value="fixture">Fictional complete evidence</option></select></label><label> Return within minutes <input type="number" min="0" max="360" value="240"></label><button>Compare constraints</button><p role="status"></p><div data-route-results></div><h3>Dated evidence, checked 2026-12-21</h3><p>Cape Spear: UNKNOWN_ACCESS. Parks Canada hours page (modified 2026-11-19, checked 2026-12-21) says grounds open year-round; June 1–October 8, 2027 building hours of 10:00–18:00 are not gate hours. Night parking, winter surface and full nighttime exit remain unverified. Sandy Pond, Terra Nova: UNKNOWN_ACCESS. Parks Canada dark-sky guidance (modified 2025-03-10, checked 2026-12-21) identifies a stargazing location; road endpoint, gate permission, walk surface and telescope position remain unresolved for the requested visit. Provincial ferries: no sailing verified. NL511 documentation retrieval failed in the retained audit. OSM/OSRM topology cannot grant permission. Google traffic routes require separately approved access. Camera metadata cannot establish permission; no camera frames are loaded.</p>`;
    host.append(root);
    const select = root.querySelector('select')!;
    const input = root.querySelector('input')!;
    const button = root.querySelector('button')!;
    const status = root.querySelector('[role=status]')!;
    const result = root.querySelector('[data-route-results]')!;
    let generation = 0;
    let decision = '2026-12-23T01:00:00Z';
    const abort = new AbortController();
    const format = (v: string) => new Intl.DateTimeFormat('en-CA', {timeZone:'America/St_Johns', dateStyle:'short', timeStyle:'short'}).format(new Date(v));
    const update = async () => {
      const current = ++generation; result.replaceChildren();
      if (!input.checkValidity() || input.value === '') { status.textContent = 'Enter a deadline from 0 to 360 minutes.'; return; }
      status.textContent = 'Reading local fictional comparison…';
      try {
        const response = await fetch(`/api/extensions/v1/m4_routes/comparison?case=${select.value}&deadline=${input.value}&decision=${encodeURIComponent(decision)}`, {signal:abort.signal});
        if (!response.ok) throw Error();
        const data = await response.json();
        if (current !== generation) return;
        if (data.synthetic !== true || !Array.isArray(data.rows)) throw Error();
        status.textContent = data.note;
        root.dataset.tripDecision = data.decision;
        const reference = document.createElement('p');
        reference.textContent = 'Selected local date '+data.reference.localDate+' · '+(data.reference.withinListedSeason?'Within':'Outside')+' the retained 2027 building season. '+data.reference.statement+' '+data.reference.limitation;
        result.append(reference);
        for (const row of data.rows) {
          const card = document.createElement('article');
          card.style.overflowWrap = 'anywhere';
          card.textContent = `${row.option}: ${row.status}. ${row.reason}. Departure ${format(row.departure)}; ready after parking/setup ${format(row.ready)}; exit after packing ${format(row.exit)}; home ${format(row.returned)}; common deadline ${format(row.deadline)}.`;
          result.append(card);
        }
      } catch { if (current === generation) status.textContent = 'Local comparison unavailable; access unknown.'; }
    };
    button.onclick = update; select.onchange = update; input.oninput = update;
    const off = providerClock.subscribe(state => { if (state.validUtc) {decision = state.validUtc; void update();} });
    void update();
    return () => { generation++; off(); abort.abort(); root.remove(); };
  }});
}} satisfies Extension;
