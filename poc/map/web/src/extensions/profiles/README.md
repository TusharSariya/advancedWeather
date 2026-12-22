# Time and altitude profiles

Open Weather · Time & altitude in the real Explorer panel, select an illustrative site, then choose a field. Native row buttons select the common clock (and hence map frame); a larger chart dot and selected table row follow the displayed clock. Local labels include the date through midnight in America/St_Johns. The surface series covers all 19 instants at one cell/scenario. The vertical profile uses 100, 500 and 1500 m above ground. Tables provide exact accessible values; both SVG paths break at missing samples. No animation or external resource is required.

The reusable `loadProfile(selection, signal, client?)` export returns `ProfileEvidence | null`: cell, scenario, selected frame, 19 nullable surface points, nullable altitude points, simulated evidence and null release/actual-availability timestamps. Consumers (#274 and #287) own abort lifetime and rendering. `localTime`, `utcForFrame` and `linePath` are also exported. Data uses the [fields client](../fields/README.md). Requests run sequentially (22 point requests per selection), never download grids in the UI, and stop on abort. Closing the panel releases the subscription and aborts requests. No persistent cache or hidden polling.

Scenario coastal-band-01 explicitly maps to A; A/B are supported. Named cells are St. John’s (234,198) and Whitbourne (209,204). Unsupported sites/scenarios, missing time and retained M1 replay return no profile; they cannot inherit sample values. Individual request failures are unavailable gaps; an entirely failed series is labelled unavailable. These fields are simulated inputs, not measured observations, calibrated forecasts or frozen replay evidence. Unknown availability cannot establish historical eligibility.

## Reproduce from repository root

```sh
npm ci --prefix poc/map/web
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/scene/generate.py poc/map/scene/output
npm run build --prefix poc/map/web
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/profiles/playwright.config.ts
git diff --check
```

The test starts the production Python API serving the production web build on loopback port 49272. Chrome must be installed. Browser traffic outside loopback is blocked and uses `?offline=1`.

Expected and verified: four passing tests; production point values compared with the corresponding raster cells for every field across all 19 surface instants and three selected altitude samples (float32 tolerance); frame 6 cloud/fog anchors 80/1 and 20/0; frame 7 and 500 m removals retain explicit gaps; unsupported site and retained replay reject; midnight labels change date. Real UI tests cover keyboard frame 6→7 selection and shared seek input, missing data, clearing site selection, and no document overflow at 320/375/1280 pixels. TypeScript and production build pass. Existing bundle-size warning remains.

Limits: automated Chrome checks do not constitute screen-reader testing or field validation. Only the two named illustrative cells are supported in this UI. Test removals use request failures; no production fixture is modified. No accuracy claim, providers, billing or deployment. No CSV or new relative links beyond the checked fields README.
