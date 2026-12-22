import type { Extension } from '../api';
export default {
  id: 'm4-alternatives', version: 1,
  activate(context) {
    return context.panel({id: 'm4-alternatives', title: 'Other forecast evidence', mount(host) {
      const title = document.createElement('p');
      title.textContent = 'No verified real overlap at both towns. Forecast skill remains unmeasured.';
      host.append(title);
      for (const text of [
        'ECMWF IFS: total cloud cover documented; paired capture required.',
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
          result.textContent = `${data.status}. ${data.limitation ?? ''} ` +
            (data.points ?? []).map((p: {site: string; value: number}) => `${p.site}: ${p.value.toFixed(1)}% cloud`).join('; ');
        } catch { if (!abort.signal.aborted) result.textContent = 'Local evidence unavailable.'; }
      };
      host.append(button, result);
      return () => { abort.abort(); host.replaceChildren(); };
    }});
  }
} satisfies Extension;
