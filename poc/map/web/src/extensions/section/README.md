# Synthetic terrain section

Terrain → Terrain section opens the real extension panel. Inputs are an invented metric grid, named `SYNTHETIC-LOCAL-ZERO-v1`, with a 0 m observer and 11 m ridge 100 m north. These are computed fixture results, not observations. Actual site clearance remains unknown. No PVGIS profile or ellipsoid height is modified or used as terrain elevation.

`model.ts` exports `HeightGrid`, `RayParameters`, `SectionResult`, `ridgeGrid`, `defaultRay`, and `solveSection(grid, ray)`. Coordinates are local east/north metres; bearings run clockwise from north. Rows increase northward. Sampling uses nearest cell centres at the specified positive spacing, including the endpoint. The maximum sampled atan2(elevation − instrument elevation, distance) is returned. Missing sampled cells invalidate the entire ray; cells off the ray do not. Range and step must be positive; a 10,000-step bound limits computation. Finite elevations can be negative. Curvature, refraction, obstacles and between-sample peaks are outside this experiment.

For #282/#284, import the same `sectionSelection` singleton from `model.ts`: `get()` returns a detached ray snapshot, `set(partial)` broadcasts, and `subscribe(callback)` supplies an immediate snapshot and returns cleanup. `createRaySelection` provides isolated stores for tests. The grid is independent of site/time selection; the panel displays current map context without assigning synthetic coverage to a map pin. Static fixture release and availability are not applicable. Consumers must use `solveSection` to validate the selected ray before displaying numeric results. No provider calls or charges.

From repository root:

```sh
npm ci --prefix poc/map/web
node --experimental-strip-types --test poc/map/web/src/extensions/section/model.test.mjs
npm --prefix poc/map/web run build
(cd poc/map/web && npx playwright test -c src/extensions/section/playwright.config.ts)
git diff --check
```

Actual results: 3 model tests passed; 1 m gives 5.710593°, 3 m gives 4.573921°, both at 100 m. Missing ridge cells, zero range, datum conflict, NaN height and out-of-grid rays returned unknown. Snapshot isolation and unsubscribe passed. Build passed (existing large bundle advisory). Three browser cases passed at 320/375/1280 px: real panel discovery, keyboard height increment, numeric result, zero-range unknown with hidden plot, recovery, panel remount and panel width. Browser traffic is restricted to loopback, API responses are stubbed unavailable, and `?offline=1` is used. No live terrain, panorama, visual screenshot review or field validation was performed. Numeric sample text accompanies the SVG. Native inputs retain keyboard interaction. No CSV changed and no relative documentation links were added.
