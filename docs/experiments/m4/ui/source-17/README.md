# Time and reference frame UI

Issue #514, parent #455. Checked 2026-12-22. Incremental spend $0; no provider acquisition or deployment.

Open the local map with `/?offline=1&forecast=1`, choose **Source catalogue** in Explorer panel, **Inspect local catalogue**, expand **Horizons manual and Astropy IERS integration**, then **Open source view**. The panel links back to the catalogue and to Dated sky geometry. Shared Sky navigation is handed to #474.

The position detail uses the existing read-only `m4_sky/sample` endpoint and retained public #18 Jupiter tables. Choose either illustrative observer or an exact half-hour UTC instant on 2027-01-10 from 00:00 through 05:00. St. John’s starts at 8.979° displayed elevation. UTC converts to America/St_Johns for display only. Source version, model, receipt, receipt age, unknown release and availability, assumed ellipsoid height, AIRLESS convention, frame, and precision limits are visible. The selected forecast remains mounted; its time is labelled separately and can be copied explicitly into the position inspector. It is not silently replaced with a Jupiter time.

The expandable provenance explains the provider-reported EOP identity from the retained #18 report, predicted orientation and future leap-second assumption. This is distinct from unavailable local IERS tables and corrections. Official Horizons and Astropy reference links are explanatory material, not live feeds. Unavailable references do not authorize corrections. No online reference availability was tested or implied.

## Reproduction and observed results

From repository root:

```sh
npm ci --offline --prefix poc/map/web --no-audit --no-fund
npm run build --prefix poc/map/web
python3.14 -m venv poc/map/server/.venv
uv pip install --offline --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
PYTHONPATH=poc/map/server python3 -B poc/map/run.py --port 49514
# Separate terminal; installed Chrome required
BASE_URL=http://127.0.0.1:49514 node poc/map/e2e/m4/ui/source-17/check.mjs
git diff --check
```

Build passed. Browser checks passed at 320 and 1280 px: actual catalogue navigation and keyboard activation; retained start value, both site selections, local timezone and manual link; unknown correction precision; repeated read shows cache reuse; off-grid instant and blank input; simulated HTTP failure; delayed malformed response rejection; cleared prior values; catalogue return and remount; no document overflow. All external requests were blocked before navigation and zero were attempted. Failure responses are test doubles, not provider evidence. The server uses bundled immutable evidence and process memoization; this change does not introduce a second cache or fetch provider data.

## Remaining evidence and handoff

Hand off navigation integration to #474 and release verification to #475. No independent ephemeris, IERS parser, local orientation correction, interpolation error bound, field measurement or measured precision is claimed. Retained 2027 sample positions are not current weather. API and missing-input checks validate the UI only. Live map geography, a configured retained forecast store, and shared cross-panel release checks remain under the existing M4 gates; the offline test does not claim real basemap validation. New component and tests are isolated and reversible; no server, shared schema or catalogue changes.
