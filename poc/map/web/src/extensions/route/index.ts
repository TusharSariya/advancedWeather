import type { Extension } from '../api';
import { timelineState } from '../timeline/state';
import { local } from '../timeline/model';
import { replayMode } from '../replay/mode';
import { journeyTrace, samples } from './model';
import './style.css';
export { journeyTrace, samples } from './model';
export type { Journey, Sample } from './model';
export default {
  id: 'route', version: 1,
  activate(context) {
    const state = timelineState(context.app), mode = replayMode(context);
    return context.panel({ id: 'route', title: 'Journey passage weather', group: 'Trip', mount(host) {
      const root = document.createElement('section'); root.className = 'route-panel';
      root.innerHTML = '<h2>Illustrative journey</h2><p>Simulated inputs and computed passage times, not observations or safe-travel advice. Schematic only; no directions. America/St_Johns.</p><label><input type="checkbox"> Remove later waypoint sample</label><p role="status"></p><div class="route-results"></div>';
      host.append(root);
      const toggle = root.querySelector('input')!, status = root.querySelector('[role="status"]')!, results = root.querySelector('.route-results')!;
      function render() {
        results.replaceChildren();
        if (!mode.active) { status.textContent = 'Journey unavailable. Enter trip mode using Frozen Jupiter trip or Trip timeline.'; return; }
        const selection = context.getSelection();
        status.textContent = 'Stipulated clear interval remains Jan 9 22:00–22:20. Edit departures in Trip timeline.';
        const evidence = toggle.checked ? samples.slice(0, 1) : samples;
        for (const journey of journeyTrace(state.inputs, selection.scenario, selection.cutoff, evidence)) {
          const section = document.createElement('section');
          const heading = document.createElement('h3'); heading.textContent = journey.option.id;
          const schematic = document.createElement('p'); schematic.className = 'route-schematic'; schematic.textContent = 'Outbound: St. John’s → synthetic waypoint → Whitbourne\nReturn: Whitbourne → St. John’s (75 min)';
          const drawing = document.createElement('div');
          drawing.innerHTML = '<svg viewBox="0 0 300 90" role="img" aria-label="Illustrative outbound and return paths between St. John’s and Whitbourne"><path d="M20 35 Q150 0 280 35 M280 55 Q150 90 20 55" fill="none" stroke="currentColor" stroke-width="2"/><circle cx="20" cy="45" r="5" fill="currentColor"/><circle cx="280" cy="45" r="5" fill="currentColor"/><text x="110" y="18" fill="currentColor">Outbound →</text><text x="110" y="88" fill="currentColor">← Return</text></svg>';
          const weather = document.createElement('p'); weather.textContent = `Waypoint +30 min: ${local(journey.passageUTC)} · ${journey.condition}. Passage UTC ${journey.passageUTC}`;
          const provenance = document.createElement('p'); provenance.textContent = journey.sample ? `Synthetic release ${journey.sample.releaseUTC}; available ${journey.sample.availableUTC}; cutoff ${selection.cutoff}` : 'No matching available synthetic sample. Condition unknown.';
          const region = document.createElement('div'); region.className = 'route-table'; region.tabIndex = 0; region.setAttribute('role', 'region'); region.setAttribute('aria-label', `${journey.option.id} itinerary`);
          const table = document.createElement('table'); table.innerHTML = '<caption>Computed itinerary</caption><thead><tr><th scope="col">Phase</th><th scope="col">Start</th><th scope="col">End</th></tr></thead><tbody></tbody>';
          for (const phase of journey.option.phases) {
            const row = document.createElement('tr');
            for (const [index, text] of [phase.name, local(phase.start), local(phase.end)].entries()) {
              const cell = document.createElement(index === 0 ? 'th' : 'td'); if (index === 0) cell.setAttribute('scope', 'row'); cell.textContent = text; row.append(cell);
            }
            table.tBodies[0].append(row);
          }
          region.append(table); section.append(heading, drawing, schematic, weather, provenance, region); results.append(section);
        }
      }
      toggle.onchange = render;
      const unsubscribe = state.subscribe(render), detach = mode.subscribe(render), unselect = context.subscribe(render);
      return () => { unsubscribe(); detach(); unselect(); toggle.onchange = null; root.remove(); };
    }});
  },
} satisfies Extension;
