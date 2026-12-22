# Provider clock (#372)

Evidence date: 2026-12-22. Local synthetic fixtures only, no forecast skill claim.

The clock uses retained package catalogue native UTC times, preferring the newest real HRDPS run. Complete receipt is its cutoff. Run, issue, release, receipt, age since run and validity remain distinct. The range control indexes native times, never the M2 quarter hours. Native browser arrow keys select exact indices. Missing hourly leads appear as explicit gaps. Selecting a new frame clears the previous area immediately; only matching package/run/validity/cutoff/generation responses commit.

The `m3:mount-clock` synchronous event supplies `{host,onFrame,dispose}`. `m3:clock-ready` supports delayed registration. `subscribeProvider` in model.ts shares persistent selection with other panels. Cloud view owns M2 restoration; this module never changes M2 time. Disposal pauses playback and removes the view subscription. Package selection and validity persist across panel switches.

## Reproduction

From repository root, using Node 26.5.0, TypeScript 7.1.2 and Vite 8.4.5:

```sh
npm ci --offline --no-audit --no-fund --prefix poc/map/web
node --test poc/map/web/src/extensions/m3-clock/model.test.mjs
npm run build --prefix poc/map/web
```

Actual: three tests pass, TypeScript and production build pass. Synthetic 2027-01-10 01:00–04:00Z renders 21:30, 22:30, 23:30 on January 9 and 00:30 January 10 in America/St_Johns. Removing 02:00Z retains only actual lead indices. Delivering the first request after the last cannot change last selection or pixels. Playback stops at the last lead; pause prevents advancing.

No external requests, bytes or spend ($0). Fixtures are in-memory synthetic metadata with no retained provider payload. Runtime performs one local catalogue request on first mount and one local area request per selection; no acquisition, polling or tile caching. Response bytes depend on retained cells. No new disk retention.

Remaining integration evidence: actual browser keyboard operation, 320/1280 layouts, M2 restoration and real retained-package playback belong to combined cloud/clock walkthrough. Model tests do not establish those visual results, provider accuracy or field performance. The one-hour gap annotation is specific to the hourly HRDPS scope.

Review refinement: compact local time rail and selected local date, night-color playback buttons, and collapsed UTC provenance details. Package options update only when the catalogue changes. Empty or rejected frames explicitly say unavailable. Four model tests now pass, including changed source/synthetic/revision/receipt/units and malformed-cell rejection. Local cached Prettier formatted the module; no package download.

## Missing-store correction

On 2026-12-22, six model tests and a real local-server browser check pass. Missing database and empty catalogue now show fixed actionable text without echoing server errors. The panel callback receives unavailable state, while the shared selection remains null: no invented package, time or invalid comparison retry. Playback and slider are hidden and disabled until actual native times exist. Concurrent mounts await one catalogue promise. Retry requires configuring the local store and explicitly reloading.

Browser rerun: build the web app, launch `uvicorn app:create_app --factory --app-dir poc/map/server --host 127.0.0.1 --port 8372` with `M3_STORE` set to a new empty temporary directory, then run `node poc/map/web/src/extensions/m3-clock/empty.browser.mjs`. Set `CLOCK_TEST_ORIGIN` if using a different free port. This uses Chrome, `?offline=1&forecast=1`, blocks non-loopback origins, asserts the connecting text disappears and empty controls are hidden, then opens Compare sites and checks no invalid-date errors or retry for a nonexistent selection. One local catalogue request, no retries, no external traffic or spending; original retained store untouched. Existing live playback and comparison tests were not modified.
