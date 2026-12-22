import type { Extension } from '../api';
const base = '/api/extensions/v1/m4_api';
const element = (tag: string, text: string) => { const e = document.createElement(tag); e.textContent = text; return e; };
export default {
  id: 'm4-api', version: 1,
  activate(context) {
    return context.panel({ id: 'm4-api', title: 'Source catalogue', mount(host) {
      const heading = element('h2', 'Local source catalogue');
      const note = element('p', 'Historical evidence; forecast skill unmeasured. Refresh inspects local files only.');
      const button = element('button', 'Inspect local catalogue');
      const output = element('div', 'Select inspect to read cached evidence.');
      output.style.overflowWrap = 'anywhere';
      output.setAttribute('aria-live', 'polite');
      const search = document.createElement('input');
      search.type = 'search'; search.placeholder = 'Filter sources'; search.setAttribute('aria-label','Filter sources');
      search.oninput = () => { output.querySelectorAll('details').forEach(e => { e.hidden = !e.textContent?.toLowerCase().includes(search.value.toLowerCase()); }); };
      host.append(heading, note, search, button, output);
      let generation = 0;
      const controller = new AbortController();
      button.onclick = async () => {
        const token = ++generation;
        output.replaceChildren(element('p', 'Reading local evidence…'));
        try {
          const [a,b] = await Promise.all(['/layers','/budget'].map(p => fetch(base+p, {signal: controller.signal}).then(r => {if (!r.ok) throw Error(); return r.json();})));
          if (token !== generation) return;
          output.replaceChildren(element('p', b.status === 'available' ? `Campaign requests/reservations: ${b.providerRequests}; bytes: ${b.providerBytes}; spend: $${b.spend} USD. Pending reservations: ${b.pendingReservations}.` : 'Campaign ledger unavailable; requests, bytes and spend unknown.'));
          for (const p of a.packages) output.append(element('p', `${p.provenance.source} · run ${p.provenance.run} · revision ${p.provenance.revision} · receipt ${p.provenance.fullReceiptUtc} · ${p.nativeTimes.length} cached hours`));
          if (!a.packages.length) output.append(element('p', 'No verified local weather package available.'));
          for (const s of a.sources) {
            const details = document.createElement('details');
            details.append(element('summary', `${s.source} · ${s.disposition}`), element('p', s.supported_fields.join(', ') || 'No verified field'), element('p', s.rights.status), element('p', s.gaps.join(' ')), element('p', s.evidence.join(' · ')));
            output.append(details);
          }
        } catch { if (!controller.signal.aborted) output.replaceChildren(element('p','Local evidence unavailable. Retry inspection; no provider refresh occurs.')); }
      };
      return () => { generation++; controller.abort(); host.replaceChildren(); };
    }});
  }
} satisfies Extension;
