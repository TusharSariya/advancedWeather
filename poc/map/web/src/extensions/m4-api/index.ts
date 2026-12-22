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
          for (const [index, s] of a.sources.entries()) {
            const details = document.createElement('details');
            details.append(element('summary', `${s.source} · ${s.disposition}`), element('p', s.supported_fields.join(', ') || 'No verified field'), element('p', s.rights.status), element('p', s.gaps.join(' ')), element('p', s.evidence.join(' · ')));
            const row = index + 1;
            const routes: Record<number,string> = {3:"m4-hrdps",4:"m4-optics",5:"m4-alternatives",16:"m4-sky",23:"m4-aurora",30:"m4-terrain",39:"m4-observations",54:"m3-cloud"};
            const destination = routes[row] ?? "m4-source-" + String(row).padStart(2,"0");
            const exists = Array.from(context.app.querySelectorAll<HTMLSelectElement>('select[aria-label="Explorer panel"] option')).some(o => (o as unknown as HTMLOptionElement).value === destination);
            if (![15,38,53].includes(row) && exists) {
              const open = element("button", "Open source view");
              open.onclick = () => context.openPanel(destination);
              details.append(open);
            }
            output.append(details);
          }
        } catch { if (!controller.signal.aborted) output.replaceChildren(element('p','Local evidence unavailable. Retry inspection; no provider refresh occurs.')); }
      };
      return () => { generation++; controller.abort(); host.replaceChildren(); };
    }});
  }
} satisfies Extension;
