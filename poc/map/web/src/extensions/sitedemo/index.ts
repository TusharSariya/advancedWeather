import type { Extension, ExtensionContext } from '../api';
import { panel, textElement as el } from '../kit/primitives';
import { mountComparison } from '../compare';
import { sessionPins, examples } from '../pins/store';
import { prepareHandoff, type TripReceiver } from './model';
import './style.css';
import { localTime } from '../profiles/model';
let registeredReceiver: TripReceiver | undefined;
export function registerTripReceiver(receiver: TripReceiver) {
  registeredReceiver = receiver;
  return () => { if (registeredReceiver === receiver) registeredReceiver = undefined; };
}
export { prepareHandoff } from './model';
export type { TripHandoff, TripReceiver } from './model';

/** Receiver injection is the #295 integration point; default never claims a trip switch. */
export function mountSiteDemo(host: HTMLElement, context: ExtensionContext, receiver?: TripReceiver) {
  const root = panel('Sites to trip', 'Illustrative inputs only. Access and local clearance are unknown.');
  root.classList.add('sitedemo-panel');
  const comparison = el('div', '');
  const stopComparison = mountComparison(comparison, context);
  const form = el('form', '');
  form.setAttribute('aria-label', 'Ordered trip sites');
  const select = (name: string, initial: string) => {
    const label = el('label', name);
    const input = el('select', '');
    input.name = name.toLowerCase(); input.id = 'sitedemo-' + input.name; label.htmlFor = input.id;
    for (const pin of examples) { const option = el('option', pin.name); option.value = pin.id; input.append(option); }
    input.value = initial; form.append(label, input); return input;
  };
  const origin = select('Origin', 'st-johns');
  const destination = select('Destination', 'whitbourne');
  const preview = el('button', 'Preview trip switch'); preview.type = 'submit';
  const status = el('p', ''); status.setAttribute('role', 'status');
  const confirmation = el('div', ''); confirmation.hidden = true;
  const description = el('p', '');
  const cancel = el('button', 'Cancel'); cancel.type = 'button';
  const confirm = el('button', 'Confirm trip switch'); confirm.type = 'button';
  confirmation.append(description, cancel, confirm); form.append(preview, status, confirmation);
  root.append(comparison, form); host.append(root);
  const invalidate = () => { confirmation.hidden = true; };
  form.onchange = invalidate;
  const stopSelection = context.subscribe(invalidate), stopPins = sessionPins.subscribe(invalidate);
  form.onsubmit = event => {
    event.preventDefault();
    try {
      const handoff = prepareHandoff(origin.value, destination.value, sessionPins.snapshot().pins, context.getSelection());
      status.textContent = (receiver ?? registeredReceiver) ? 'Review before switching.' : 'Trip receiver unavailable. Preview only; comparison is preserved.';
      description.textContent = `St. John’s → Whitbourne · ${localTime(handoff.context.validUTC!)} / ${handoff.context.validUTC} · scenario ${handoff.context.scenario} · target ${handoff.context.target ?? 'unknown'}. Reset trip assumptions and trip results. Map comparison stays in memory. Grid weather and arbitrary coordinates are excluded.`;
      confirm.disabled = !(receiver ?? registeredReceiver); confirmation.hidden = false; cancel.focus();
    } catch (error) { status.textContent = (error as Error).message; invalidate(); }
  };
  cancel.onclick = () => { invalidate(); status.textContent = 'Cancelled. Comparison preserved.'; preview.focus(); };
  confirm.onclick = () => {
    try {
      const handoff = prepareHandoff(origin.value, destination.value, sessionPins.snapshot().pins, context.getSelection());
      const receive = receiver ?? registeredReceiver;
      if (!receive) throw Error('Receiver unavailable');
      receive(handoff); invalidate(); status.textContent = 'Trip context handed to receiver.'; preview.focus();
    } catch { status.textContent = 'Trip switch failed. Comparison preserved; retry the preview.'; invalidate(); }
  };
  return () => { stopSelection(); stopPins(); stopComparison(); root.remove(); };
}
export default { id: 'sitedemo', version: 1, activate(context) {
  return context.panel({ id: 'sitedemo', title: 'Sites to trip', group: 'Sites', mount: host => mountSiteDemo(host, context) });
} } satisfies Extension;
