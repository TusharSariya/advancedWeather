# Composed scene controls (#255)

`main.ts` mounts `mountControls` over the map shell. The served manifest is
fetched and validated before any frame request; there is no generated-data
fallback in the application. Keep the #252 local API running for the demo.

Exports: `controls.clock` exposes seek/step/play/pause/retry; `subscribe(listener)`
returns unsubscribe and immediately reports the complete controller state,
including requested index and committed frame. `getValidFrame()` returns the
last controller frame (check status before presenting it). `getMap()` returns
only a ready map. `events` is the app element, emitting `mapstate`, `siteselect`
and `framechange`. The frame controller remains authoritative for clock and
valid time. Layer opacity never changes readings or requests data.

## Reproduce from repository root

```sh
cd poc/map/web
npm ci --offline
npm run build
npm test
npx playwright test -c src/controls/browser.config.ts
npx --offline prettier@3.6.2 --check src/controls src/main.ts
```

The controls browser tests intercept the manifest and exact frozen generator
bytes locally. All non-loopback traffic is blocked. Chrome agent walkthroughs
cover 320, 375 and 1280 widths with failed map, both text readings, opacity
independence, layer restoration, native modal Escape/focus return, End-key
seek across midnight, stopping at 18, extent reset, frame failure/retry and
malformed-manifest rejection before frame requests. The existing seven shell
checks cover offline geography, coordinates without API, map retries, separate
phone marker/panel bounds and short desktop extent. Expected: all pass.

Keyboard walkthrough: Tab to each town and Enter; open Layers & opacity,
Space toggles each checkbox and arrows change each opacity; Escape returns
focus to the opener. Tab to Scene time; Home/End and arrows seek. Play/Pause
never autoplays. Retry weather and Retry map recover independently. Visible
focus uses a high-contrast outline. Native slider value text includes the
full local date, time and NST. This is automated browser/agent evidence, not
human usability or screen-reader speech validation.

Limitations: simulated values are not calibrated forecasts or probabilities.
Map outage keeps both readings and timeline available; missing values remain
unknown. Loading names the requested time separately and hides old overlays.
Mobile content scrolls vertically to keep all controls and attribution readable.
Build reports the inherited large MapLibre bundle warning. No live provider,
paid request, deployment, or real field validation occurred.

Verified result: production build, seven unchanged shell tests and six controls
browser tests pass. Prettier 3.6.2 and `git diff --check` pass. Extra regression
checks hold requested time apart from committed time during a delayed seek,
retain text after renderer failure, and preserve manifest recovery after town
selection. No relative file links or CSV files were introduced by this change.
