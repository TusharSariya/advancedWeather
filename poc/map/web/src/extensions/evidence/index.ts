import { LatestRequest, type Extension } from '../api';
import { panel, textElement } from '../kit/primitives';
import { createEvidenceAdapter } from './adapter';
import { evidenceCard } from './component';
export * from './model';
export { createEvidenceAdapter } from './adapter';
export { evidenceCard } from './component';
export default {
  id: 'evidence', version: 1,
  activate(context) {
    return context.panel({ id: 'evidence', title: 'Origin & limits', group: 'Sites', mount(host) {
      const view = panel('Origin & limits', 'Local sources at the selected site and time. Raw readings are excluded from frozen decisions when historical receipt is unknown. Metadata verification is not site verification.');
      const label = textElement('label', 'Illustrative evidence site ');
      const select = document.createElement('select');
      select.setAttribute('aria-label', 'Illustrative evidence site');
      for (const [value, name] of [['', 'Choose site'], ['st-johns', 'St John’s (illustrative)'], ['whitbourne', 'Whitbourne (illustrative)']]) {
        const option = textElement('option', name); option.value = value; select.append(option);
      }
      label.append(select);
      const output = textElement('div', '');
      const request = new LatestRequest();
      const adapter = createEvidenceAdapter();
      const render = () => {
        const selection = context.getSelection();
        select.value = selection.site ?? '';
        output.replaceChildren(textElement('p', 'Loading local evidence…'));
        void request.load(adapter, { ...selection }, records => output.replaceChildren(...records.map(evidenceCard)))
          .catch(() => output.replaceChildren(textElement('p', 'Evidence unavailable: local data request failed.')));
      };
      const choose = () => context.select({ site: select.value || null });
      select.addEventListener('change', choose);
      view.append(label, output); host.append(view); render();
      const stop = context.subscribe(render);
      return () => { request.dispose(); stop(); select.removeEventListener('change', choose); view.remove(); };
    }});
  },
} satisfies Extension;
