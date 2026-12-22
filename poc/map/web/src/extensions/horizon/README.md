# Retained terrain horizon (#280)

Open Explorer panel → Terrain horizon, then choose either illustrative town using
its existing map control. The chart and keyboard-scrollable semantic table use
#21's local coarse-profiles.json directly; coarse-comparison.json supplies an
optional exact UTC comparison against the application's active valid time.
No provider or backend request is required. PVGIS / European Commission JRC
attribution remains visible. These are computed DEM geometry, not observations.

`getProfile(site)` returns a frozen profile for `st-johns` or `whitbourne`, or null
for unsupported sites, including the #20 western alternative. Exact centres are
47.56/-52.71 and 47.42/-53.55. `samplePair(profile, bearing)` returns frozen left
and right samples and a fractional position; the last sector wraps to north.
It returns null for missing samples or invalid bearings. Clearance remains
unknown even with known terrain angles. `normalize(rows)` converts PVGIS south
azimuth to true north clockwise and removes the repeated north endpoint;
conflicting endpoints throw. Missing heights remain null. Profiles retain unknown
datum; the track's 50 m ellipsoid assumption cannot establish compatibility.
No height experiment or simulated terrain is presented.

From repository root:

```sh
npm ci --prefix poc/map/web
npm --prefix poc/map/web run build
npx --prefix poc/map/web playwright test -c poc/map/web/src/extensions/horizon/playwright.config.ts
git diff --check
```

Expected and actual: production build passes; all four browser cases pass.
API tests verify 48 samples, 7.5° spacing, the retained north value, wrap,
missing sample/pair, conflicting north rejection, unsupported western site,
unknown datum, exact Whitbourne longitude and absent-time comparison.
Real UI cases exercise town switching, initial unknown state, 48 table rows,
keyboard table focus/scroll, no panel overflow at 320/375/1280 pixels and removal
on panel switch. External requests are blocked and offline mode is used.
Screenshots were inspected for mobile and desktop. The test intentionally runs
without the weather API: its unavailable scene is visible and no comparison is
invented. Full combined weather/track integration and field clearance are not
validated. Source release and actual availability remain unknown; received time
is not treated as either. No CSV changes or relative documentation links.

Comparison lookup accepts a target argument: Jupiter or an unset target uses
the explicitly labelled Jupiter reference; any other target returns null.
Regression coverage checks Jupiter, unset reference and synthetic target rejection.
