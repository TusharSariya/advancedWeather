# Terrain coverage extension

Refs #470. Evidence date 2026-12-22. Open **Explorer panel → Site · Terrain coverage**. Both public anchors have real retained PVGIS profiles; St. John's has a retained NRCan paired centre cell. Whitbourne has no retained paired cell. The western samples in #4 are not Whitbourne. This is an offline projection, with no new acquisition or coverage claim.

The direction slider wraps 360° to true north and interpolates the original 7.5° brackets. The height control changes only a hypothetical ground-plus-height elevation; it does not modify PVGIS or assert compatible datums. Centre-cell projected footprint coordinates and source metadata are expandable. Terrain sections beyond that cell, fine horizon coverage, MRDEM, buildings and land cover remain unavailable. Actual clearance stays unknown. Missing and stale modes are explicitly synthetic fault demonstrations and remove all numerical terrain output.

Inputs: [retained raster evidence](../../20-elevation-coverage/observed.json), [coarse profiles](../../21-horizon-mask/coarse-profiles.json), [combined integration](../../4-horizon-integration/README.md). Source timestamps and source asset references remain in the exported record. NRCan uses CGVD2013; PVGIS vertical datum and angular error are unknown. These static records have no forecast validity hour and do not reproduce total cloud. No numerical difference from the M3 retained centre heights or original PVGIS samples is introduced.

Reproduce from repository root:

```sh
python3 -B poc/map/server/m4/terrain/export.py
python3 -B poc/map/server/m4/terrain/check.py
npm ci --offline --prefix poc/map/web --no-audit --no-fund
npm run build --prefix poc/map/web
python3.14 -m venv poc/map/server/.venv
uv pip install --offline --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/run.py --port 49571
# separate terminal
node poc/map/e2e/m4/terrain/check.mjs
```

Measured checks pass: exact coordinates, source height agreement, missing Whitbourne coverage, bearing registration, rejected wrong-coordinate and void inputs, deterministic export. Production browser checks pass at 320 and 1280 pixels: both towns, keyboard direction wrap, missing/stale withholding and recovery, no horizontal overflow, zero external requests. TypeScript/Vite build passes with the existing bundle-size warning. Python 3.14.3 and locked Node dependencies were used. No field observations or measured terrain accuracy are supplied.

The extension bundles only already committed public evidence; repeated UI changes reuse the same imported object with no fetch. #458 SQLite requires forecast initialization and validity in its key, which these static records do not possess. No artificial timestamps or campaign database writes were introduced; static bundling is the appropriate reuse path here. New requests: 0; transferred provider bytes: 0; cost: $0; retained-source policy unchanged. Attribution remains NRCan / OGL-Canada-2.0 and European Union JRC / PVGIS as in the upstream audits. No new providers or payloads require source intake changes. No private coordinates, credentials or new source payloads are exported.

Unresolved acceptance evidence: real fine-resolution sections, qualified MRDEM/building/land-cover samples at both anchors, independent geographic transformation and measured obstruction error. Projected cell coordinates expose the retained registration but subpixel offset is unknown. Missing fine coverage withholds clearance. No panorama dependency was added.

## Map bearing brackets

The map now draws the selected direction and its two native PVGIS bearing brackets at both public anchors. Dashed rays have an explicitly arbitrary 10 km display length. They do not claim a terrain section, coverage extent or obstruction clearance. Missing/stale demonstration modes remove the rays. The original NRCan projected footprint remains inspectable, with its unresolved geographic registration unchanged.

Checks passed for independent great-circle distance, cardinal direction, north wrap and invalid coordinates using `node --experimental-strip-types poc/map/e2e/m4/terrain/sector.mjs`. Build and both terrain browser suites passed at 320 and 1280 pixels, including keyboard, missing/stale clearing and zero external requests. Set BASE_URL and run `node poc/map/e2e/m4/terrain/check.mjs` and `node poc/map/e2e/m4/ui/source-30/check.mjs` against the local server. No provider requests or spending occurred.

#470 remains open for geographic registration of the retained NRCan footprint, additional fine terrain and surface records, and the missing source coverage. #474 and #475 can use the bearing brackets without interpreting ray length as measured terrain extent.

## Independent horizontal registration

Offline PROJ 9.8.0 checked the retained EPSG:3979 cell with network access disabled. Run `python3 -B docs/experiments/m4/terrain/registration.py` with the installed cs2cs executable. EPSG:4326 authority axis order is latitude then longitude. The public anchor transforms to easting 2970508.772088659 m, northing 864983.374488845 m, inside the retained 1 m rectangle. Its projected distance from the pixel centre is about 0.300 m. Corner conversion back to projected coordinates agrees within 0.0001 m. Reversed geographic axes fail containment.

This supersedes the earlier missing mathematical registration check. It does not measure horizontal datum epoch error, survey accuracy, vertical datum compatibility or local obstruction. The derived subpixel offset describes the chosen coordinate transformation. Original capture metadata remains unchanged. The one-metre footprint stays in the numeric inspection view because it is below useful map visibility at regional scale. Additional source coverage still keeps #470 open. No provider requests or new dependencies were used.

## Retained WorldCover native inspection (2026-12-22)

The subsequent retained ESA WorldCover v200/2021 capture now supplies land cover at both public anchors, superseding the earlier land-cover unavailable statement above. It does not resolve MRDEM, buildings, surface heights or clearance. Open **Terrain coverage**, choose the town and direction, then **Zoom to retained land-cover footprint** and **Inspect 21 native cells**. The white dashed rectangle marks the retained 401 × 401 crop. Coloured polygons are individual native cells sampled along the chosen true bearing; blank areas between polygons are not classified by this overlay. Pixel dimensions are 1/12000 degree in EPSG:4326 (nominal 10 m product), not uniform 10 m squares. The anchor falls on a grid edge; the deterministic containing-cell convention uses the southeast pixel.

`GET /api/extensions/v1/m4_terrain/worldcover?site=st-johns&bearing=90` (also `whitbourne`) returns source/edition, receipt, expiry, payload digest, attribution, legend/colours, class counts, masked count, crop bounds, centre cell and ray. Each cell has native row/column, class code/name, availability mask and `[west,south,east,north]` bounds. Ray cells add `distanceM`; spherical destinations use true north clockwise, every 50 m through 1 km. These are sampled cells, not a continuous obstruction transect. Bearing wraps at 360 degrees. Unknown classes and masked cells have null class codes. Nonfinite bearings, malformed arrays, unknown towns, missing/expired records or integrity failures yield 422 with a generic unavailable message. No data path or credentials are returned. The UI clears prior pixels on failure and on synthetic missing/stale modes.

The standard-library decoder accepts only NPY v1, shape (401,401), C-order, structured Map uint8 then Map_1 float32. It checks metadata identity/grid and each availability mask. Crop offsets reproduce the retained acquisition's native affine offsets: `round((lon+180)*12000)-200`, `round((84-lat)*12000)-200`. This is source-grid registration, not a new survey. The private retained metadata object is selected by field `metadata`; no request is made to list assets. Local cache records are verified for permissions, digest, metadata and expiry in query-only SQLite transactions. The effective expiry is the earlier of pixels and metadata. Acquisition key dates are not presented as forecast initialization/release/validity: this is the 2021 annual edition. Original release time and per-pixel classification confidence are unavailable; the mask measures availability only.

Measured native results:

| Anchor | Centre | Valid / masked | Water cells | Tree-cover cells |
|---|---|---|---|---|
| St. John's | 50 Built-up | 160801 / 0 | 15587 | 73209 |
| Whitbourne | 30 Grassland | 160801 / 0 | 24641 | 79427 |

Both native arrays contain adjacent water and land pixels. An independent NumPy decoder agrees with the standard-library counts and selected ray samples. This verifies the source values, including water boundaries; it does not validate the 2021 classification against present-day field observations. Synthetic masked, unknown-class, malformed, missing and expired cases pass separately. Real arrays contain no masked cells, so no real mask-gap evidence is claimed.

Reproduce with the retained local cache available (do not acquire data implicitly):

```sh
PYTHONPATH=poc/map/server python3 -B poc/map/server/m4/terrain/check_worldcover.py
# Optional: run the same check using an existing Python environment with NumPy
# to exercise its independent decoder comparison. NumPy is not a runtime dependency.
npm run build --prefix poc/map/web
PYTHONPATH=poc/map/server poc/map/server/.venv/bin/python -B -m poc.map.server.app --scene-dir poc/map/scene/output --port 49470
# Separate terminal:
BASE_URL=http://127.0.0.1:49470 node poc/map/e2e/m4/terrain/worldcover.mjs
BASE_URL=http://127.0.0.1:49470 node poc/map/e2e/m4/terrain/check.mjs
BASE_URL=http://127.0.0.1:49470 node poc/map/e2e/m4/ui/source-30/check.mjs
```

WorldCover, retained terrain and #527 browser tests pass at 320 and 1280 pixels with external requests blocked, keyboard bearing wrap, recovery and no overflow. Existing independent PROJ registration and sector tests also pass. Build passes with the existing bundle-size warning. No new dependencies, production-cache writes, provider requests, downloaded bytes or costs: $0 for this follow-up. Repeated reads use retained SQLite bytes. No raw arrays are committed. The retained cache governs expiry/rights; a clean checkout without it displays unavailable, not invented land cover. Attribution: ESA WorldCover project 2021, contains modified Copernicus Sentinel data (2021), CC BY 4.0. Remaining limitations: annual age, no per-cell confidence, only two bounded crops and sampled rays, no building/tree heights, no current obstruction/access/clearance claims.
