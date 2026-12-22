import type { Extension } from '../api';
import { panel, textElement } from '../kit/primitives';
import { exampleEvidence } from './model';
import { evidenceCard } from './component';
export * from './model';
export { evidenceCard } from './component';
export default {
  id: 'evidence', version: 1,
  activate(context) {
    return context.panel({ id: 'evidence', title: 'Origin & limits', group: 'Sites', mount(host) {
      const view = panel('Origin & limits', 'Local disclosure examples. Simulated inputs and computed angles are not observations. Metadata verification is not site verification.');
      const label = textElement('label', 'Illustrative evidence site ');
      const select = document.createElement('select');
      select.setAttribute('aria-label', 'Illustrative evidence site');
      for (const [value, name] of [['', 'Choose site'], ['st-johns', 'St John’s (illustrative)'], ['whitbourne', 'Whitbourne (illustrative)']]) {
        const option = textElement('option', name); option.value = value; select.append(option);
      }
      label.append(select);
      const output = textElement('div', '');
      const render = () => {
        const selection = context.getSelection();
        select.value = selection.site ?? '';
        output.replaceChildren(...exampleEvidence(selection.site, selection.validUTC, selection.cutoff).map(evidenceCard));
      };
      const choose = () => context.select({ site: select.value || null });
      select.addEventListener('change', choose);
      view.append(label, output); host.append(view); render();
      const stop = context.subscribe(render);
      return () => { stop(); select.removeEventListener('change', choose); view.remove(); };
    }});
  },
} satisfies Extension;
