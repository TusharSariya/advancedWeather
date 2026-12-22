import type { Extension } from '../api';
export default { id: 'm4-validation', version: 1, activate(context) {
  return context.panel({ id: 'm4-validation', title: 'Validation quality', group: 'Trip', mount(host) {
    const root = document.createElement('section');
    const heading = document.createElement('h2'); heading.textContent = 'Fictional validation outcomes';
    const status = document.createElement('p'); status.setAttribute('role', 'status');
    const button = document.createElement('button'); button.textContent = 'Read local validation';
    const result = document.createElement('pre');
    root.append(heading, status, button, result); host.append(root);
    status.textContent = 'Opt-in fictional records only. Independent camera, instrument, visual and telescope results; forecast skill unmeasured.';
    const abort = new AbortController();
    button.onclick = async () => {
      button.disabled = true; result.textContent = '';
      try {
        const response = await fetch('/api/extensions/v1/m4_validation/quality', { signal: abort.signal, cache: 'no-store' });
        if (!response.ok) throw Error();
        const data = await response.json();
        if (data.synthetic !== true) throw Error();
        const lines = [`Records: ${data.records}`, `Independent event groups: ${data.events}`, `Paired slots: ${data.paired_slots}`, `Unknown quality: ${data.unknown_records}`];
        for (const kind of ['instrument', 'camera', 'visual', 'telescope']) {
          for (const site of ['COAST-A', 'INLAND-B']) {
            const outcome = data.outcomes?.[kind]?.[site];
            lines.push(`${kind} ${site}: ${['success', 'failure'].includes(outcome) ? outcome : 'unknown'}`);
          }
        }
        result.textContent = lines.join('\n');
      } catch { status.textContent = 'Local validation unavailable. Outcomes unknown.'; }
      finally { button.disabled = false; }
    };
    return () => { abort.abort(); root.remove(); };
  }});
}} satisfies Extension;
