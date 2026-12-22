# IFS and HRDPS point comparison

Refs #502. Verified December 22, 2026.

Open the local app with `?offline=1&forecast=1`. Choose **Other forecast evidence**. The model control offers paired, IFS control and HRDPS views. The time control shares the retained provider clock. Click or focus a native map point to inspect its town card.

At December 23 00 UTC, retained IFS gives 100% cloud at both towns. The HRDPS values are 67.725% and 95.500%. Differences are +32.275 and +4.500 percentage points. Distinct native markers preserve the grid coordinates, cell identifiers and IFS town distance. At 01 UTC the IFS values and differences disappear while HRDPS reads 98.975% and 82.775%. This is one model comparison and supplies no forecast skill estimate.

The API reads existing retained evidence. No provider request, acquisition, campaign write or new storage occurs. Attribution, initialization, receipts, units, control-member designation and unknown release remain visible. Source privacy and expiry are enforced by the existing API. Missing or malformed responses clear IFS output.

Run from the repository root with the existing locked dependencies.

```sh
npm ci --offline --prefix poc/map/web --no-audit --no-fund
npm run build --prefix poc/map/web
PYTHONPATH=poc/map/server python3 -B poc/map/run.py --port 49502
# In a second terminal
node poc/map/e2e/m4/ui/source-05/check.mjs
```

The browser check accepts BASE_URL for a combined local checkout. Installed Chrome passes at 320 and 1280 pixels with real cache values, keyboard activation of a map point, model switching, missing-response clearing, no horizontal overflow and zero external requests. The missing response is a synthetic fault. The production TypeScript/Vite build passes with its existing bundle-size advisory.

Shared persistent geography and catalogue navigation are owned by #551. This issue modifies only the IFS panel and its markers. Its current base restores the simulated background when leaving Provider forecast. The combined #551 behavior needs integration verification before claiming the complete navigation acceptance. Qualified native regional IFS coverage, additional IFS hours, release time and ensemble members remain unavailable. Markers represent point evidence. No new regional grid is inferred.

Review corrections validate HRDPS provenance and matching initialization before calculating differences. Map activation uses the canonical st-johns selection key. IFS and HRDPS labels use opposing anchors above the forecast canvas. Browser checks now verify the selected site, marker separation and mismatched-run withholding. The earlier test at poc/map/e2e/m4/alternatives/replay.spec.ts expects one concatenated paragraph and the old missing message. Those assertions are incompatible with these cards and remain outside this issue’s write scope.

Combined verification includes #551 and #500 at origin/master 01e797ac49fa2cf43f6a303c2bb41a33b275975f. Both native label pairs now use site-specific opposing anchors, preserving coordinates. Phone and desktop tests assert the full rectangles do not overlap at either town. The real forecast persists through the comparison, and the shared catalogue now links this panel. Regional and multi-hour IFS evidence limits remain.
