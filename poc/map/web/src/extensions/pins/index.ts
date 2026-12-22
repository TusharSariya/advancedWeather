import type { Extension } from '../api';
import { panel, textElement } from '../kit/primitives';
import { examples, sessionPins } from './store';
import './pins.css';
export { sessionPins, createPinStore, examples } from './store';
export type { Pin, PinSnapshot } from './store';
export default {
  id: 'pins', version: 1,
  activate(context) {
    let syncing = false;
    const stopStore = sessionPins.subscribe(state => {
      syncing = true;
      context.select({ site: state.active?.id ?? null });
      syncing = false;
    });
    const stopSelection = context.subscribe(selection => {
      if (syncing || selection.site === sessionPins.snapshot().active?.id) return;
      if (selection.site === null) { sessionPins.select(null); return; }
      const example = examples.find(p => p.id === selection.site);
      if (example) sessionPins.add(example.coordinates);
      else if (selection.site) sessionPins.select(selection.site);
    });
    const stopPanel = context.panel({ id: 'pins', title: 'Session pins', group: 'Sites', mount(host) {
      const view = panel('Session pins', 'Illustrative locations only. Access and local clearance unknown. Pins stay in memory; reload clears them.');
      view.classList.add('pins-panel');
      view.append(textElement('p', 'While this panel is open, click an uncovered part of the map to add a point. Use the town buttons when the map is unavailable.'));
      const choices = textElement('div', '', 'pins-choices');
      const list = textElement('ul', '', 'pins-list');
      list.setAttribute('role', 'list');
      const status = textElement('p', ''); status.setAttribute('role', 'status');
      const button = (label: string, action: () => void) => { const b = textElement('button', label); b.type = 'button'; b.onclick = action; return b; };
      for (const example of examples) choices.append(button(`Add ${example.name}`, () => sessionPins.add(example.coordinates)));
      const clear = button('Clear pins', () => { sessionPins.clear(); choices.querySelector('button')?.focus(); });
      view.append(choices, clear, status, list);
      const stop = sessionPins.subscribe(state => {
        list.replaceChildren(); clear.disabled = !state.pins.length;
        status.textContent = state.active ? `Active: ${state.active.name}. ${state.active.coverage === 'outside' ? 'Outside coverage (unsupported by local fixtures).' : 'Illustrative fixture location; no observed evidence.'}` : 'No pins selected.';
        for (const pin of state.pins) {
          const row = textElement('li', '');
          const select = button(pin.name, () => { sessionPins.select(pin.id); list.querySelector<HTMLButtonElement>(`[data-pin="${pin.id}"]`)?.focus(); });
          select.dataset.pin = pin.id; select.setAttribute('aria-pressed', String(state.active?.id === pin.id));
          row.append(select, button(`Remove ${pin.name}`, () => {
            sessionPins.remove(pin.id);
            const id = sessionPins.snapshot().active?.id;
            (id ? list.querySelector<HTMLButtonElement>(`[data-pin="${id}"]`) : choices.querySelector('button'))?.focus();
          })); list.append(row);
        }
      });
      let attached: ReturnType<typeof context.basemap.getMap>;
      const click = (event: { lngLat: { lng: number; lat: number }; originalEvent: MouseEvent }) => {
        if ((event.originalEvent.target as HTMLElement)?.closest('button')) return;
        sessionPins.add([event.lngLat.lng, event.lngLat.lat]);
      };
      const attach = () => { attached?.off('click', click); attached = context.basemap.getMap(); attached?.on('click', click); };
      attach(); context.app.addEventListener('mapstate', attach);
      host.append(view);
      return () => { stop(); attached?.off('click', click); context.app.removeEventListener('mapstate', attach); view.remove(); };
    }});
    return () => { stopPanel(); stopSelection(); stopStore(); sessionPins.clear(); };
  },
} satisfies Extension;
