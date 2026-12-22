# Weather blend (#273)

Open **Weather → Weather blend** in the real explorer. Fixed bottom-to-top order is total cloud, fog, surface wind speed, then map place names. Each field has independent visibility and opacity, a legend while visible and available, and a nearest-cell numeric reading for the selected illustrative site. Reset restores cloud 50%, fog 65%, wind 75%. No composite number is inferred from overlapping colours.

All inputs are simulated v2 fields from the production local API. Release and actual availability remain unknown. These results are computed fixture evidence, not observations or measured forecast accuracy. Wind speed uses the #271 vector calculation; it is shown as a scalar speed raster, not particle motion. Unknown sites remain unknown. UTC selection comes from the application; this panel does not create another clock.

## Interfaces for scenario comparison

- `model.ts`: `BlendState`, `BlendId`, `ids`, `resetBlend()` and `BlendCache`. Each reset returns independent mutable state. Cache keys contain scenario, frame and field; only successful completed reads are cached, with LRU eviction above 24 slices (about 7.5 MiB). A caller owns cancellation and selection generation checks.
- `renderer.ts`: `mountBlendRenderer(context, uniquePrefix)`, exposing `show(state, data)`, `clear()` and `dispose()`. Use separate prefixes and contexts for simultaneous views. `blendStyle(id)` supplies legends. Wind input to this renderer is a derived speed raster with joint component validity, not the eastward component alone.
- `index.ts`: registered panel, owns cancellation and generation guards, clears old values/legends before reads, distinguishes missing slices from hidden fields, and retains numbers if rendering fails. It suppresses v1 cloud/fog while active and restores previous visibility on dismissal. M1 replay is unavailable and never receives this overlay.

## Reproduction

From repository root:

```sh
npm ci --prefix poc/map/web
python3 -B poc/map/scene/generate.py poc/map/scene/output
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
npm run build --prefix poc/map/web
(cd poc/map/web && npx playwright test --config src/extensions/blend/playwright.config.ts)
git diff --check
```

Actual results: production TypeScript/Vite build passed; 3 browser tests passed at 320, 375 and 1280 CSS pixels against the production Python API on loopback port 49273. Browser requests outside that origin are blocked; all navigation uses `?offline=1`. Existing bundle-size warning remains.

Expected and observed checks: frame 6 coastal cloud remains 80% and fog Present; wind has an independent m/s reading; zero opacity preserves the number and reports Hidden; all off reports Hidden; reset restores 50%; keyboard ArrowRight changes cloud opacity to 51%; rapid seeks 7→8→6 settle on the active time and coastal 80%; injected fog HTTP 503 reports Missing slice while cloud remains available; M1 trip mode reports unavailable. No horizontal document overflow at the three tested widths. Screenshots are emitted into ignored Playwright test output.

Limits: browser assertions verify UI state and API integration, not pixel-perfect layer restoration or GPU colour calibration. Cache eviction and adversarial responses that ignore cancellation are not separately stress-tested. No live providers, field observations, access validation or forecast accuracy claims. Fixed stacking order is explicit, not drag-reorderable. There are no CSVs or relative documentation links in this addition.
