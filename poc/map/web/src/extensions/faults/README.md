# Simulated transport faults

The Lab panel registers only when `import.meta.env.DEV` is true and is off by default. Normal production builds register no fault panel or controls; this extension adds no API routes. Enable it to wrap the existing local
FieldsClient cloud-total raster adapter. Shared envelope and field validation
remain active. Requests use the current application's selection and valid time.
The panel clears its raster before requests and suppresses the underlying v1
cloud/fog layers while enabled; reset/close restores their visibility. M1 mode
is rejected by the adapter. No retained M1 data is edited.

`transport.ts` exports `ScriptedTransport`, `FaultSession`, `presets`, `revisions`
and `decision` for combined demonstrations. Set `session.transport.preset`, call
`request(selection)`, then `flush()` to deliver virtually delayed responses.
`reset()` invalidates requests and clears pixels and trace. `requested`,
`displayed`, and `trace` expose explicit IDs and exclusion reasons. The adapter
preserves the selection, scenario and all payload identities without averaging.
A failed raster does not discard the independent immutable decision text.

Named scripts: healthy, timeout, missing, expired, out-of-order, recovery.
Delays are virtual. Expired/missing/timeout are explicit simulated transport
failures; they are not claims that the v2 provider includes expiry metadata.
The synthetic revision table separately records run, release, actual receipt
and validity (frame 6: 01:30Z, 22:00 America/St_Johns). At 00:00Z the earlier
revision is eligible; the replacement received at 00:10Z is eligible at a new
00:15Z cutoff. The original frozen decision remains unchanged.

## Reproduction

From the repository root, with Node 26 and Chrome installed:

```sh
npm ci --prefix poc/map/web
npm run build --prefix poc/map/web
node poc/map/web/src/extensions/faults/test.mjs
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/scene/generate.py poc/map/scene/output
poc/map/server/.venv/bin/python -B -m poc.map.server.app --scene-dir poc/map/scene/output --port 8000
# In another terminal, start the development frontend (proxies the local API):
npm run dev --prefix poc/map/web -- --port 49298
# In another terminal:
node poc/map/web/src/extensions/faults/browser.mjs
# Check the built frontend served directly by FastAPI on port 8000:
node poc/map/web/src/extensions/faults/production.mjs
git diff --check
```

Actual results: build passed; transport test passed immutable cutoff decisions,
receipt exclusion, timeout/missing/expired clearing, seek-before-retry,
out-of-order latest-only recovery, reset and mismatched-envelope rejection.
This test uses local adapters and makes zero network calls. The real registered
UI test passed at 320, 375 and 1280 CSS pixels: disabled default, keyboard enable,
healthy validated raster loading, timeout trace, seek to frame 7 with independent numeric point text, delayed old responses, recovery at frame 8 and reset. External requests are blocked by the browser test. Reset with a pending delayed response also leaves the trace empty.

The development overlay test runs in Vite against FastAPI and its generated local fixtures. The separate production absence test checks that the built frontend has no fault option, fault controls or fault API requests, and that fault API URLs return 404. The default coastal-band-01 selection maps to synthetic scenario A, consistent with the existing cloud panel. Independent point text explicitly names illustrative grid cell 128,128; it is not a selected-site estimate. A running local field API is needed for successful raster rendering. Faults target this panel's v2 cloud-total layer, not other extensions.
The revision demonstration is independent simulated evidence, not a mutation
of retained M1 decisions or a forecast-skill observation. No percentage claims.
