import { replayMode } from '../replay/mode';
import type { Extension } from '../api';
import { panel, textElement } from '../kit/primitives';
import { evidenceCard } from '../evidence/component';
import { timelineState } from '../timeline/state';
import { local } from '../timeline/model';
import { evaluateAccess, fixture, type Scenario } from './model';
export * from './model';
export default { id: 'access', version: 1, activate(context) {
  return context.panel({ id: 'access', title: 'Access & departure', group: 'Trip', mount(host) {
    const view = panel('Access & departure', 'Simulated access only. No real access, sightline or permission verified. Full shared timeline visit includes pack-up. Home remains a separate option.');
    const label = textElement('label', 'Remote access scenario '), select = document.createElement('select');
    select.setAttribute('aria-label', 'Remote access scenario');
    for (const key of ['assumed','closed','short','withheld','expired','late','sightline']) { const item = textElement('option', key); item.value = key; select.append(item); }
    label.append(select); const output = textElement('div', ''); output.setAttribute('aria-live','polite'); view.append(label, output); host.append(view);
    const state = timelineState(context.app), mode = replayMode(context);
    const enter = textElement('button', 'Enter simulated trip mode'); enter.onclick = () => mode.enter(); view.prepend(enter);
    const render = () => {
      const selection = context.getSelection(); output.replaceChildren();
      if (!mode.active) { output.textContent = 'Enter trip mode to evaluate access.'; return; }
      for (const option of state.options) {
        const input = fixture(option.site, selection.cutoff, selection.validUTC, option.id === 'home' ? 'assumed' : select.value as Scenario);
        const result = evaluateAccess(option, input);
        output.append(textElement('h3', `${option.id}: ${result.state}`), textElement('p', result.reasons.join(' · ')));
        if (result.visit) output.append(textElement('p', `Required visit: ${local(result.visit.start)} → ${local(result.visit.end)} America/St_Johns (${result.visit.start} → ${result.visit.end})`));
        if (result.failedInterval) output.append(textElement('p', `Failed interval: ${result.failedInterval.start} → ${result.failedInterval.end}`));
        output.append(evidenceCard(input.evidence));
      }
    };
    select.onchange = render; const stop = state.subscribe(render), unsubscribe = context.subscribe(render), detach = mode.subscribe(render);
    return () => { stop(); unsubscribe(); detach(); enter.onclick = null; select.onchange = null; view.remove(); };
  }});
}} satisfies Extension;
