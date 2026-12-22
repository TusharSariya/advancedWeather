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
