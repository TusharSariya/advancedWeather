# Scalar weather maps

Open **Weather → Temperature & observing conditions** in the explorer. Eight simulated surface fields use the production v2 fields API, shared UTC selection and the cloud module's `mountRaster`. Named illustrative sites and in-grid map clicks sample the same nearest cell shown on the map. Only A, B and coastal-band-01 (A) scenarios are supported. M1 replay is excluded. Release and actual availability remain unknown; these are computed fixtures, not observations or measured forecast skill.

`model.ts` exports `scalarDescriptors` (field ID, label, interpretation), `formatValue(field,value)` and `fieldStyle(field)` for layer controls. Scales use the fixed fields-client domain split into thirds, independent of frame. Lower, middle and upper bins are dark blue, blue and pale; unknown is a checkerboard. Legends state units and boundaries; definitions explain direction without implying a universal temperature optimum. Transparency is a synthetic raw index, never a success percentage. Smoke absence does not fill missing aerosol data. Invalid ranges, including humidity above 100%, are rejected.

The panel clears stale data on changes, cancels pending requests and disposes listeners and raster resources on close. Renderer errors retain numeric evidence and are reported separately from API errors. Default v1 cloud/fog overlays are hidden while this panel is active and restored afterward.

## Reproduce

From the repository root, install the normal local Python server prerequisites and run:

```sh
npm ci --prefix poc/map/web
npm run build --prefix poc/map/web
npm exec --prefix poc/map/web -- playwright test --config poc/map/web/src/extensions/scalars/playwright.config.ts
git diff --check
```

The test configuration starts the real production server on loopback port 49270, generates local fixtures, and blocks external browser requests using `?offline=1`. Five tests cover model probes and all eight maps at 320, 375 and 1280 pixels, native keyboard selection, no horizontal overflow, HTTP 503 clearing, close cleanup and replay exclusion. Exact local model overrides expect and obtain −2 °C (`-2 °C`), −4 °C, `0 mm/h`, `1.5 arcsec`, smoke `Absent`, and missing aerosol `Unknown`. Every field's low and high endpoints yield RGBA [30,65,90,210] and [200,220,235,210], with raster/point parity. Humidity 101 throws. No field observations, cloud spend, live provider access or forecast accuracy evaluation occurs. GPU pixel-level correctness and assistive-technology testing remain unmeasured. No CSV or relative document links changed.
