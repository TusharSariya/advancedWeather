import { LatestRequest, type Extension } from '../api';
import { panel, textElement } from '../kit';
import { catalogue, createTargetAdapter, filterTargets } from './catalogue';
import './targets.css';
export * from './catalogue';
export default {
  id: 'targets', version: 1,
  activate(context) {
    // Optional peer: the catalogue remains usable when the dome is not installed.
    const peers = import.meta.glob<{ setDomeTargetAdapter?: (factory: typeof createTargetAdapter) => (() => void) }>('../dome/index.ts');
    let disposed = false;
    let disconnect: (() => void) | undefined;
    const loadDome = peers['../dome/index.ts'];
    if (loadDome) void loadDome().then(module => {
      if (!disposed) disconnect = module.setDomeTargetAdapter?.(createTargetAdapter);
    }).catch(error => context.report(error));
    context.onCleanup(() => { disposed = true; disconnect?.(); });
    return context.panel({ id: 'targets', title: 'Target catalogue', group: 'Sky', mount(host) {
      const view = panel('Target catalogue', 'Offline examples · computed reference and invented demonstrations, not observations.');
      view.classList.add('targets-panel');
      const search = document.createElement('search');
      const query = document.createElement('input');
      query.type = 'search'; query.id = 'targets-query'; query.spellcheck = false;
      const queryLabel = textElement('label', 'Search name or ID'); queryLabel.htmlFor = query.id;
      const type = document.createElement('select'); type.id = 'targets-type';
      const typeLabel = textElement('label', 'Object class'); typeLabel.htmlFor = type.id;
      for (const value of ['all', 'planet', 'star', 'deep-sky']) type.add(new Option(value, value));
      const results = textElement('div', '', 'targets-results');
      const info = textElement('p', '', 'targets-info'); info.setAttribute('role', 'status');
      const time = textElement('p', '', 'targets-time');
      const request = new LatestRequest(); const adapter = createTargetAdapter();
      function updatePressed() {
        for (const button of results.querySelectorAll<HTMLButtonElement>('button[data-target]')) {
          button.setAttribute('aria-pressed', String((context.getSelection().target ?? 'jupiter') === button.dataset.target));
        }
      }
      function renderOptions() {
        results.replaceChildren();
        const matches = filterTargets(query.value, type.value);
        if (!matches.length) results.append(textElement('p', 'No matching targets. Change the search or class.'));
        for (const target of matches) {
          const button = textElement('button', `${target.name} · ${target.id} · ${target.type} · ${target.evidence}`);
          button.type = 'button'; button.dataset.target = target.id;
          button.setAttribute('aria-pressed', String((context.getSelection().target ?? 'jupiter') === target.id));
          button.onclick = () => context.select({ target: target.id });
          results.append(button);
        }
      }
      query.oninput = renderOptions; type.onchange = renderOptions;
      search.append(queryLabel, query, typeLabel, type);
      view.append(search, results, time, info); host.append(view); renderOptions();
      const stop = context.subscribe(selection => {
        updatePressed();
        const target = catalogue.find(t => t.id === (selection.target ?? 'jupiter'));
        time.textContent = `Site: ${selection.site ?? 'none'} · Valid UTC: ${selection.validUTC ?? 'unavailable'} · Target: ${selection.target ?? 'jupiter'}`;
        if (!selection.site) {
          request.dispose();
          info.textContent = `${target?.evidence ?? 'Unknown'} · Choose St. John's or Whitbourne on the map to see a sample. No coordinates.`;
          return;
        }
        info.textContent = `Loading ${target?.evidence ?? 'unknown'} sample…`;
        void request.load(adapter, { ...selection }, data => {
          info.textContent = data.status === 'ready'
            ? `${data.record.evidence} · ${target?.provenance} · Azimuth ${data.record.azimuthDeg.toFixed(2)}° · AIRLESS altitude ${data.record.altitudeDeg.toFixed(2)}° · release and availability unknown`
            : `${target?.evidence ?? 'Unknown'} · Unavailable: ${data.reason}. No coordinates.`;
        }).catch(() => { info.textContent = 'Request failed. No coordinates. Retry by selecting a target.'; });
      });
      return () => { stop(); request.dispose(); query.oninput = null; type.onchange = null; view.remove(); };
    } });
  },
} satisfies Extension;
