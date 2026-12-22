import type { Extension } from '../api';
import { loadReplay } from '../replay/trace';
import { replayMode } from '../replay/mode';
import { timelineState } from '../timeline/state';
import { explain, pairedCounts, type Counterfactual } from './model';
import './style.css';
export default { id: 'outcomes', version: 1, activate(context) {
  return context.panel({ id: 'outcomes', title: 'Time gained and missed', group: 'Trip', mount(host) {
    const state = timelineState(context.app), mode = replayMode(context), abort = new AbortController();
    const root = document.createElement('section'); root.className = 'trip-outcomes';
    root.innerHTML = '<h2>Time gained and missed</h2><p>Simulated Jupiter inputs · computed evidence, not observations. Shared trip timeline; continuous goal 10 minutes. Local interval Jan 9 2027 22:00–22:20 America/St_Johns, joined on UTC.</p><label>Counterfactual <select disabled><option value="baseline">Both sites have the gap</option><option value="home-cloudy">Only home loses the gap</option><option value="unobserved">Away alternative unobserved</option></select></label><button type="button">Edit shared timeline</button><p role="status">Loading retained M1 evidence…</p><div class="outcome-results"></div>';
    host.append(root);
    const select = root.querySelector('select')!, status = root.querySelector('[role=status]')!, results = root.querySelector('.outcome-results')!;
    root.querySelector('button')!.onclick = () => context.openPanel('timeline');
    let counts: ReturnType<typeof pairedCounts> | undefined;
    function render() {
      results.replaceChildren();
      if (!counts) return;
      select.disabled = !mode.active;
      if (!mode.active) { status.textContent = 'Outcomes unavailable outside trip mode. Open the shared timeline to enter.'; return; }
      status.textContent = 'Uses current shared sandbox constraints. Map valid time remains independent.';
      const wrapper = document.createElement('div'); wrapper.className = 'outcome-table'; wrapper.tabIndex = 0; wrapper.setAttribute('role', 'region'); wrapper.setAttribute('aria-label', 'Outcome comparison');
      const table = document.createElement('table'); table.innerHTML = '<caption>Minutes relative to staying home</caption><thead><tr><th scope="col">Option</th><th scope="col">Usable</th><th scope="col">Extra</th><th scope="col">Travel</th><th scope="col">Goal and binding constraint</th></tr></thead>';
      const body = document.createElement('tbody');
      for (const row of explain(state.inputs, select.value as Counterfactual)) {
        const tr = document.createElement('tr'); tr.dataset.option = row.id;
        [row.id, row.usableMinutes ?? 'Unknown', row.extraMinutes ?? 'Unknown', row.travelMinutes, `${row.success === null ? 'Unknown' : row.success ? 'Goal fits' : 'Goal missed'}. ${row.binding}`].forEach((value, i) => {
          const cell = document.createElement(i === 0 ? 'th' : 'td'); if (i === 0) cell.setAttribute('scope', 'row'); cell.textContent = String(value); tr.append(cell);
        }); body.append(tr);
      }
      table.append(body); wrapper.append(table); results.append(wrapper);
      const p = document.createElement('p'); p.textContent = `Independent #34 paired scenario weights: ${counts.both} joint successes, ${counts.rescues} rescues, ${counts.losses} losses, ${counts.neither} joint failures; ${counts.unknown} unknown, total ${counts.total}. These frozen weights do not change with sandbox edits. Separate from the #15 ensemble of 64 members and the deterministic timeline. Neither is calibrated odds; never pooled.`; results.append(p);
    }
    select.onchange = render;
    const offState = state.subscribe(render), offMode = mode.subscribe(render);
    void loadReplay(abort.signal).then(replay => { if (!abort.signal.aborted) { counts = pairedCounts(replay); mode.enter(); render(); } }).catch(() => { if (!abort.signal.aborted) { counts = undefined; results.replaceChildren(); select.disabled = true; status.textContent = 'Retained evidence unavailable or invalid. No comparison displayed.'; } });
    return () => { abort.abort(); offState(); offMode(); root.remove(); };
  }});
}} satisfies Extension;
