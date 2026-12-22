import type { Extension } from '../api';
export default {
  id: 'm4-alternatives', version: 1,
  activate(context) {
    return context.panel({id: 'm4-alternatives', title: 'Other forecast evidence', mount(host) {
      const title = document.createElement('p');
      title.textContent = 'Retained IFS and HRDPS comparison at both towns. Forecast skill remains unmeasured.';
      host.append(title);
      for (const text of [
        'ECMWF IFS: total cloud cover documented; read the retained capture below.',
        'GEPS / REPS: cloud member qualification required. REPS removal is planned for early February 2028.',
        'ERA5: historical reference only; excluded from departure forecasts.',
        'Reference: 2026-12-23 00:00 UTC / December 22 20:30 America/St_Johns. No network acquisition occurs in this panel.'
      ]) { const p = document.createElement('p'); p.textContent = text; host.append(p); }
      const button = document.createElement('button');
      button.textContent = 'Read retained local IFS capture';
      const result = document.createElement('p');
      const abort = new AbortController();
      button.onclick = async () => {
        result.textContent = 'Reading local cache…';
        try {
          const response = await fetch('/api/extensions/v1/m4_alternatives/replay', {signal: abort.signal});
          if (!response.ok) throw Error('unavailable');
          const data = await response.json();
          result.textContent = `${data.status}. ${data.limitation ?? ''} Receipt ${data.receipt ?? 'unknown'}; release ${data.release ?? 'unknown'}. ${data.attribution ?? ''}. HRDPS receipt ${data.hrdpsReceipt ?? 'unknown'}; ${data.hrdpsCitation ?? ''}. ${data.nativeLevel ?? ''} ` +
            (data.points ?? []).map((p: {site: string; value: number; hrdpsReference: number; differencePoints: number}) => `${p.site}: ${p.value.toFixed(1)}% cloud; HRDPS ${p.hrdpsReference.toFixed(3)}%; difference ${p.differencePoints.toFixed(3)} percentage points`).join('; ');
        } catch { if (!abort.signal.aborted) result.textContent = 'Local evidence unavailable.'; }
      };
      host.append(button, result);
      return () => { abort.abort(); host.replaceChildren(); };
    }});
  }
} satisfies Extension;
