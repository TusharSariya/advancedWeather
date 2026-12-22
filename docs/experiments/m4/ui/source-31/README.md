# Regional terrain UI

Issue #528, parent #455. Updated December 22, 2026 with $0 incremental spend.

Open Source catalogue → Inspect local catalogue → NRCan MRDEM → Open source view. Select St. John’s or Whitbourne, then Regional elevation, Sector profile or High-resolution transition. The selected forecast and valid time remain available. The explicit MRDEM choice never silently substitutes another terrain source.

The component reads `/api/extensions/v1/m4_terrain/mrdem` from the local server with site and true bearing. Qualified responses display the native 30 m support, source cell elevation and mask, native CRS/bounds, WGS84 footprint, datum, edition, receipt, expiry, attribution and digest. The map outlines retained transformed native corners, using explicitly labelled geographic bounding envelopes only when native corners are absent. Profile samples preserve missing-cell gaps; the accessible sample list exposes each elevation, mask and footprint. Profiles describe ground, not a surface model, skyline or individual tree clearance. Unknown acquisition age and uncertainty stay unknown. Cross-source height comparisons remain blocked without compatible datums.

Missing, expired or malformed records clear prior values and map cells. Invalid bearings do not fetch. Site changes cancel earlier requests; late results cannot replace the current selection. Leaving the panel removes its overlay and request. The existing high-resolution centre evidence is a separate view; lack of retained high-resolution evidence does not establish provider coverage absence.

## Verification

- Production TypeScript/Vite build passed.
- Synthetic contract checks passed for void/null and outside-footprint handling, expired data, wrong units, inconsistent masks, malformed bounds, mismatched selection, unsupported resolution, missing datum, reversed distance and nonzero provider calls. These are failure fixtures, not source evidence.
- Offline Chrome checks at 320 and 1280 pixels passed catalogue navigation, keyboard controls, invalid bearing, delayed missing response, stale-value clearing, cleanup, no horizontal overflow and zero browser requests to external origins.
- Real retained MRDEM checks passed at both widths and both towns against the #470 backend, including every displayed profile sample and repeated identical local responses. St. John’s center is 1.4472342729568481 m and Whitbourne center is 67.2622299194336 m, both CGVD2013, native EPSG:3979 30 m cells. Real 500 m and 1 km transition checks also compare the local `/hrdem` crop envelope. Each northward profile has 21 retained samples at 50 m intervals to 1 km. The tested edition is `mrdem · 2026-06-22`. These values are provider terrain, not scientific field validation.
- A synthetic all-void response derived from retained data withholds center elevation and profile; it does not supply replacement values. The real northward profiles contain valid cells, so the void case remains a failure-injection check.
- Repository preflight: eight tests passed; `git diff --check` passed.

With #470’s backend and retained campaign cache available, run from the repository root:

```sh
npm ci --offline --prefix poc/map/web --no-audit --no-fund
npm run build --prefix poc/map/web
node poc/map/e2e/m4/ui/source-31/record-check.mjs
PYTHONPATH=poc/map/server poc/map/server/.venv/bin/python -B -m poc.map.server.app --port 49528
# In another shell; BASE_URL may point to another loopback server.
node poc/map/e2e/m4/ui/source-31/check.mjs
REQUIRE_MRDEM=1 node poc/map/e2e/m4/ui/source-31/check.mjs
```

The browser check compares displayed elevations and every profile sample to the retained local API response for both towns. Required-data mode fails on missing provider records. Repeated responses must be identical with `sourceRequests: 0`; the browser blocks external traffic. Backend acquisition and immutable-cache evidence belong to [#470’s terrain report](../../terrain/README.md).

NRCan’s [CanElevation documentation](https://nrcan.github.io/CanElevation/stac-dem-mosaics/) lists `mrdem-30` and documents bounded COG access through STAC. This UI worker made no provider acquisitions. The [earlier MRDEM research](../../../source-mrdem/README.md) remains historical documentation, not a local coverage claim.

Handoff to #474 for shared navigation and #475 for combined validation. Both towns demonstrate explicit regional selection. At 500 m and 1 km along the northward profile, regional cell bounds are disjoint from the retained 1 m HRDEM crop envelope at both towns. The transition view shows the fine envelope in blue and those regional cells in gold. The checks verify “outside retained fine terrain coverage”; provider coverage beyond that crop remains unknown. No cross-resolution blend or unsupported height comparison is claimed.
