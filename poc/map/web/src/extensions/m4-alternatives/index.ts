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
        'Reference: 2026-12-23 00:00 UTC / December 22 21:30 America/St_Johns. No network acquisition occurs in this panel.'
      ]) { const p = document.createElement('p'); p.textContent = text; host.append(p); }
      return () => host.replaceChildren();
    }});
  }
} satisfies Extension;
