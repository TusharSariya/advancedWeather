import type { Extension } from '../api';
import { panel, statusRow, disclosure, legend, textElement } from './primitives';
import './kit.css';
export * from './primitives';
export default {
  id: 'kit', version: 1,
  activate(context) {
    const shell = context.app.querySelector<HTMLElement>('#extension-shell');
    shell?.classList.add('kit-shell');
    context.onCleanup(() => shell?.classList.remove('kit-shell'));
    return context.panel({ id: 'kit', title: 'Evidence guide', group: 'Display', mount(host) {
      const view = panel('Reading the evidence', 'Local example gallery · illustrative values, not field observations or measured forecast skill.');
      const time = textElement('p', '', 'kit-time');
      view.append(time, textElement('p', 'Unknown does not mean clear. A zero is a known numeric value.', 'kit-warning'));
      const stop = context.subscribe(selection => {
        time.textContent = selection.validUTC
          ? `Active valid time · ${new Date(selection.validUTC).toLocaleString('en-CA', { timeZone: 'America/St_Johns' })} (America/St_Johns) · ${selection.validUTC}`
          : `Active valid time unavailable · ${selection.frameStatus}`;
      });
      view.append(
        statusRow('simulated', 'Cloud example', '0 (synthetic value)'),
        statusRow('computed', 'Illustrative cloud difference', `${40 - 25} percentage points between synthetic cloud amounts of 40% and 25%`),
        statusRow('verified', 'Gallery metadata', 'Seven example states defined locally'),
        statusRow('unknown', 'Missing cloud estimate', null),
        statusRow('loading', 'Pending example', 'Awaiting data with no value displayed'),
        statusRow('stale', 'Expired example', 'Not valid for this decision'),
        statusRow('failed', 'Unavailable example', 'Load failed with no value displayed'),
        disclosure('How to interpret these labels', legend([
          { state: 'simulated', text: 'Invented fixture input.' },
          { state: 'computed', text: 'Derived result; not automatically calibrated.' },
          { state: 'verified', text: 'A metadata check, not verification of forecast skill.' },
        ])),
      );
      host.append(view);
      return stop;
    }});
  },
} satisfies Extension;
