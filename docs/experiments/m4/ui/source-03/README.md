# HRDPS map readings

Refs #500. Checked December 22, 2026.

Open Provider forecast, then choose Weather · HRDPS weather layers in Explorer panel. Choose a native hour and field. The retained provider clock drives the controls and both town markers. Total cloud uses the verified M3 package, while temperature, dew point, relative humidity and wind use the local M4 cache API. Weather readings represent two nearest cells. The marker labels and table retain native units and indices.

At December 22 21:30 NST, cloud reads 98.975% and 82.775%, with wind 7.290 and 4.290 m/s. The three common hours work. At December 23 03 UTC weather values and markers clear while total cloud remains available at 90.725% and 87.700%. Missing cloud levels, precipitation, fog and visibility remain unqualified.

The panel discards old responses after field or clock changes, removes its markers on exit, and redraws markers after map recovery. Source receipt remains separate from query cutoff. No provider calls or cache writes occur.

Run the locked build, start the local server with PYTHONPATH=poc/map/server and port 49500, then run:

```sh
npm run build --prefix poc/map/web
node poc/map/e2e/m4/ui/source-03/check.mjs
git diff --check
```

The browser check accepts BASE_URL for another loopback port. Chrome at 320 and 1280 pixels passed retained cloud/wind, all three shared hours, missing weather at 03 UTC, preserved cloud, native markers and keyboard focus with zero external attempts or horizontal overflow. The build passed with its existing large bundle advisory.

Shared persistent map/camera state and catalogue navigation are owned by #551 and need combined verification. These checks establish UI consistency with retained forecasts. They supply no forecast skill or new observations. Cost and acquired provider bytes are zero.

Review correction adds an unmount guard around clock initialization, checks the active real HRDPS run before admitting any weather field, pauses playback on manual hour changes and places markers above the provider canvas. Browser checks also hold a weather response while leaving the panel and confirm that no markers reappear. Keyboard Enter activates the native town marker. These checks passed at both widths.
