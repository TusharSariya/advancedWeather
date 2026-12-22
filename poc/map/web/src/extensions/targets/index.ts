import { LatestRequest, type Extension } from '../api';
import { panel, textElement } from '../kit';
import { catalogue, createTargetAdapter, filterTargets } from './catalogue';
import './targets.css';
export * from './catalogue';
export default {
  id: 'targets', version: 1,
  activate(context) {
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
        renderOptions();
        const target = catalogue.find(t => t.id === (selection.target ?? 'jupiter'));
        time.textContent = `Site: ${selection.site ?? 'none'} · Valid UTC: ${selection.validUTC ?? 'unavailable'} · Target: ${selection.target ?? 'jupiter'}`;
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
