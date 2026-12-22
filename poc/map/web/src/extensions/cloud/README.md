# Cloud, fog and visibility

Open Weather → Cloud, fog & visibility in the real explorer. All fields come from the local simulated v2 adapter. This is computed fixture evidence, not observed weather or measured forecast skill. UTC valid time follows the main clock; release and actual availability remain unknown. Low/middle/high are provider deck identifiers with unspecified height boundaries; total is independently supplied, not a sum. Fog is a categorical surface flag and never substitutes for visibility in km.

`cloudDescriptors`, `formatValue` and `fieldStyle` in `model.ts` expose labels, definitions, units and thresholds. The panel samples named illustrative cells or the clicked nearest grid cell; unsupported sites do not inherit St. John’s. Scenario `coastal-band-01`, `coastal` and `A` map to A, `inland` and `B` to B; other scenarios fail closed. M1 replay has no field fetch or cloud display.

## Reusable map API

`raster.ts` exports `Raster` (the FieldsClient result), `RasterStyle` (`legend`, optional `opacity`, `color(value|null,c,r)`), `rasterPixels`, and `mountRaster(context,id)`. The returned object has `show(raster,style)`, `clear()` and `dispose()`. Use a unique ID for every comparison raster. Each canvas preserves the 256 × 256 grid, categorical cell patterns and nearest resampling; map symbols remain above the layer. Consumers own accessible HTML legends, request cancellation and selection/map-state subscriptions. Missing cells reach the palette as null. Consumers can inspect independent samples using the fields library's `sampleRaster`. No additional dependencies or eager downloads.

The panel aborts stale requests, clears old displays immediately, suppresses the original v1 overlays while mounted, restores visibility on close, and releases map listeners/sources. Data errors are distinct from renderer errors; numeric text remains available after a rendering failure. Closing removes all feature controls and requests.

## Reproduce

From repository root, after normal local server installation:

```sh
npm ci --prefix poc/map/web
python3 -B poc/map/scene/generate.py poc/map/scene/output
npm run build --prefix poc/map/web
node --test poc/map/web/src/extensions/cloud/model.test.mjs
npx --prefix poc/map/web playwright test -c poc/map/web/src/extensions/cloud/playwright.config.ts
git diff --check
```

The test launches a loopback server on 49269 and blocks external browser requests. At widths 320, 375 and 1280 it expects and obtains frame-6 St. John’s low/middle/high/total 60/50/10/80%, fog present, visibility in km, an independently masked middle deck reading Unknown, and total remaining 80%. It checks a second zoom with unchanged categorical point text, produces `fog-zoom.png` in the test output directory, exercises HTTP 503, closes the panel, and checks M1 exclusion. Build and diff checks pass. No CSV changes or relative document links.

Limitations: screenshots demonstrate synthetic rendering only, not scientific forecast accuracy. Layer height boundaries and historical availability are not supplied by the fixture. Zoom rendering uses MapLibre nearest sampling; this test does not measure GPU pixel-level correctness. Unsupported scenarios and invalid valid times fail closed. The map API does not arbitrate multiple extensions competing for the same layer ID; consumers must use unique IDs and dispose them.
