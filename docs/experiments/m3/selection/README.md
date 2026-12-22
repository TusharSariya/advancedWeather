# One retained selection across Forecast and comparison

Evidence date: 2026-12-22. Refs #393.

The Forecast heading now offers a keyboard accessible Compare sites view. Both town cards use the existing singleton provider clock's current area and native site indices. Opening comparison pauses playback and keeps the map, clock, generation and selected hour mounted. Returning restores the same controls. The optional `?forecast=1` deep link opens Forecast after registration; the default remains M2. The offline notice describes disabled background tiles, not forecast availability.

Comparison clears both cards on loading or error, distinguishes a missing cell from a null value, and offers a local-frame retry. Before any provider state exists it directs the user back to Forecast to inspect package availability. The map's renderer failure notice remains visible. No forecast values or retained payloads are committed here.

## Reproduce

From the repository root, install only cached dependencies:

```sh
npm ci --offline --prefix poc/map/web --no-audit --no-fund
python3.14 -m venv poc/map/server/.venv
uv pip install --offline --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/run.py --port 49393
# In another terminal:
node poc/map/web/src/extensions/m3-selection/check.mjs
```

The check needs the permitted retained package in the existing local store. No acquisition is performed. Expected and actual: PASS at 320 and 1280 px for both towns at all four native hours, matching the Forecast readings, keyboard entry/back, restored slider after each navigation and after M2 exit, no horizontal overflow, zero external requests. Production TypeScript/Vite build passed. The scene startup verified the independent 19-frame M2 fixture (2,490,368 bytes). Browser routes block every external origin. The focused delayed-read case holds a real loopback area response, opens comparison while loading (zero old cards), closes the feature before releasing the response, then verifies the provider panel/canvas remain absent and the independent M2 timeline is visible with all 19 frames. This passes at both widths. The renderer notice is selected from direct child status paragraphs so clock mount timing cannot change its identity. The four provider-clock unit tests also pass, including old response rejection and source/revision/receipt/unit mismatch checks.

Inputs: retained HRDPS run 2026-12-22 00:00 UTC, complete receipt 10:14:37.210127 UTC, four validity instants on December 23 from 00 through 03 UTC. Issue and receipt remain distinct, and all displayed local times use America/St_Johns. Native cells and null masks are read from the area response used by the layer, not independently selected. Node 26.5.0; Python 3.14.3; locked TypeScript 7.1.2, Vite 8.4.5, Playwright 1.66.1. Build retains the existing large-bundle warning.

Cost: $0. No external/provider requests or bytes. Comparison navigation makes no request; frame selection uses the existing loopback API. Retention of the existing read-only permitted store is unchanged. No credentials, private coordinates or new source payloads are exported.

## Downstream interface

The comparison creates a near-top `[data-m3-trip-controls]` host and dispatches `m3:mount-trip-controls` on window with `{host, dispose?}`. A consumer mounts into `host` and assigns a disposer. It should dispatch `m3:trip-controls-ready` on activation so an already-open view can connect. The comparison invokes its disposer on back, panel exit and extension cleanup. Consumers use `providerClock` and `subscribeProvider` from `../m3-clock/model`; they must not independently select a forecast or change its cutoff.

## Limits

This is historical forecast display evidence, not field observations, measured forecast skill, calibrated success odds or proof of continuous clear weather. Town coordinates are illustrative anchors. A missing local store cannot reproduce the real-value check; its UI provides recovery rather than synthetic fallback. Source switching and late response rejection are inherited from the provider clock and require the fault integration suite for complete end-to-end coverage. No terrain, access or trip feasibility claim is introduced.
