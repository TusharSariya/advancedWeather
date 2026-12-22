# Provider cloud layer (#371)

Evidence date: 2026-12-22. Local-only implementation; no provider acquisition,
external requests, deployment or spending. External transferred bytes: 0;
cost: $0. No new retained provider artifacts or tile caches.

The Forecast entry mounts the clock handshake owned by #372. One committed area
response drives geographic native-cell polygons and both town readings. Native
corners are projected through the current map; no screen-grid interpolation is
used. Clear cells have a blue fill, missing cells an amber outline, and outside
cells have no geometry. Native cell outlines delineate the available crop.
The layer is semi-transparent, preserving the island basemap. The two town
anchors are labelled. Dates use America/St_Johns; clock controls retain separate
issue, receipt, cutoff and valid time. ECCC attribution stays visible.

On entry the simulated timeline, readout, layer controls and markers are hidden;
weather map layers are hidden and simulated playback paused. Exit restores their
prior visibility and playback. Renderer failure clears the overlay and preserves
current textual readings. Loading/error removes prior-frame pixels. Clock
registration retries until mounted, and its cleanup runs on exit.

## Reproduction

From a clean checkout with the locked dependencies already in the local npm cache:

```sh
npm ci --offline --no-audit --no-fund --prefix poc/map/web
npm run build --prefix poc/map/web
cd poc/map/web
npx --offline playwright test --config src/extensions/m3-cloud/playwright.config.ts
```

Versions: MapLibre GL 6.23.1, Vite 8.4.5, TypeScript 7.1.2,
Playwright 1.66.1. Tests deny all browser origins other than loopback and use
`?offline=1`. The synthetic fixture is inline in `cloud.spec.ts` and retained in
Git. Its clear St. John's cell and missing Whitbourne cell are illustrative,
not measured observations or forecast skill evidence.

Expected and actual: build passed; four browser harness cases passed at 320 and
1280 pixel widths and projection scale factors 8 and 11. They verify distinct
clear/missing colours, both town text values, simulated controls/layer suppression,
failure preserving numeric text, and exit restoration.

## Remaining integration evidence

The harness uses a substitute map projection, not actual WebGL zoom levels.
Independent API point reads versus rendered projected samples, crop-edge pixel
checks, real package playback, keyboard navigation and visual inspection on
phone/desktop remain for the integrated #373 demonstration. These tests do not
establish all of #371's spatial acceptance checks. No field observations or
calibration claims are made. Canvas outlines for very dense crops may require
visual tuning after real-package integration. Layer selection currently targets
weather/cloud/fog layer IDs; future simulated layers need explicit suppression.

## Visual review correction

Combined local QA with clock commit `b54ae838`, retained HRDPS data and real
MapLibre projection at 320 and 1280 pixels was inspected on 2026-12-22.
External origins were blocked and offline basemap used. The desktop shell now
has 690 pixels of usable height at an 830 pixel viewport, and the mobile drawer
shows both town readings before clock controls. Canvas respects device pixel
ratio, only crop boundary edges are stroked, and values use at most three decimals.
Provider-only styles preserve accessible map tools and attribution; the camera,
simulated intro, site controls and original layer visibility restore on exit.
These screenshots validate layout, not independent geographic point matching.

Provider renderer recovery regression: the desktop map status now occupies the
free left map lane, clear of both zoom tools and the forecast panel. Tests at
1001 and 1280 pixels invoke the development map failure hook, assert the full
status box does not overlap either control group, click Retry normally, and
observe the map returning to ready. All six cloud tests pass. Rules apply only
to active provider mode above 1000 pixels, leaving mobile and M2 styling intact.
