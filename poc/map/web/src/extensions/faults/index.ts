import type { Adapter, Extension } from '../api';
import { FieldsClient, frameForUTC } from '../fields/client';
import { mountRaster, type Raster } from '../cloud/raster';
import { fieldStyle } from '../cloud/model';
import { REPLAY_SCENE } from '../replay/trace';
import { decision, FaultSession, presets, type Preset } from './transport';
export default {
  id:'faults', version:1,
  activate(context) {
    return context.panel({id:'faults', title:'Simulated transport faults', group:'Lab', mount(host) {
      host.innerHTML = '<p>Opt-in simulated transport · exploratory grid only. No observations. The retained M1 trace is unchanged.</p><label><input type="checkbox" data-fault-enable> Enable local simulation</label><label>Script <select data-fault-preset></select></label><button data-fault-retry>Retry latest</button><button data-fault-flush>Deliver delayed responses</button><button data-fault-reset>Reset</button><p role="status" data-fault-status></p><pre data-fault-trace style="white-space:pre-wrap;overflow-wrap:anywhere"></pre>';
      const enable = host.querySelector<HTMLInputElement>('input')!;
      const select = host.querySelector<HTMLSelectElement>('select')!;
      presets.forEach(p => select.add(new Option(p,p)));
      const status = host.querySelector<HTMLElement>('[role=status]')!;
      const trace = host.querySelector<HTMLElement>('pre')!;
      const layer = mountRaster(context, 'faults-raster');
      const client = new FieldsClient();
      const adapter: Adapter<Raster> = {id:'faults-local-fields', async load(s, signal) {
        if (!s.validUTC || s.scene === REPLAY_SCENE || !['A','B'].includes(s.scenario)) throw Error('Exploratory A/B selection required');
        const data = await client.raster(s.scenario as 'A'|'B', frameForUTC(s.validUTC), 'cloud_total', 0, signal);
        return {version:1, selection:{...s}, data};
      }};
      const session = new FaultSession(adapter, layer.clear, data => {
        try { layer.show(data, fieldStyle('cloud_total')); }
        catch { throw Error('Rendering unavailable; local data validated'); }
      });
      let closed = false;
      const hidden = new Map<string, import('maplibre-gl').VisibilitySpecification | undefined>();
      function suppress() {
        const map = context.basemap.getMap();
        if (!map || !enable.checked) return;
        for (const id of ['weather-cloud','weather-fog']) {
          if (!map.getLayer(id)) continue;
          if (!hidden.has(id)) hidden.set(id, map.getLayoutProperty(id, 'visibility'));
          map.setLayoutProperty(id, 'visibility', 'none');
        }
      }
      function restore() {
        const map = context.basemap.getMap();
        hidden.forEach((value,id) => { if (map?.getLayer(id)) map.setLayoutProperty(id,'visibility',value); });
        hidden.clear();
      }
      context.app.addEventListener('mapstate', suppress);
      function render() {
        if (closed) return;
        status.textContent = `Requested: ${session.requested ?? 'none'} · Displayed: ${session.displayed ?? 'none'}`;
        trace.textContent = JSON.stringify({simulated:true, original:decision('2027-01-10T00:00:00Z'), later:decision('2027-01-10T00:15:00Z'), transport:session.trace}, null, 2);
      }
      async function update() {
        if (!enable.checked) return;
        suppress();
        session.transport.preset = select.value as Preset;
        const pending = session.request({...context.getSelection()}); render(); await pending; render();
      }
      enable.onchange = () => { if (enable.checked) void update(); else {session.reset(); restore(); render();} };
      select.onchange = () => { void update(); };
      host.querySelector<HTMLButtonElement>('[data-fault-retry]')!.onclick = () => {void update();};
      host.querySelector<HTMLButtonElement>('[data-fault-flush]')!.onclick = () => session.transport.flush();
      host.querySelector<HTMLButtonElement>('[data-fault-reset]')!.onclick = () => {enable.checked=false; select.value='healthy'; session.reset(); restore(); render();};
      const unsubscribe = context.subscribe(() => {void update();}); render();
      return () => {closed=true; unsubscribe(); context.app.removeEventListener('mapstate', suppress); session.reset(); restore(); layer.dispose(); host.replaceChildren();};
    }});
  },
} satisfies Extension;
