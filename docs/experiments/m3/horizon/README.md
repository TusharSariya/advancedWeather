# Site terrain evidence (#381)

Offline check dated 2026-12-22. Public town anchors are illustrative, not observing-site recommendations. No network requests, downloaded bytes, cloud resources, spending or refresh jobs were used. Retain the small derived JSON with the repository; no raw imagery or private data is included.

Run from the repository root with Python 3.9+ (tested Python 3.15.2, standard library):

```sh
python3 -B -m unittest discover -s poc/map/server/m3/horizon -v
python3 -B -m poc.map.server.m3.horizon > docs/experiments/m3/horizon/result.json
```

The [result](result.json) contains both site records, all 22 retained Jupiter trajectory samples and two explicitly synthetic acceptance calculations. Expected and actual: synthetic 12° against 8–10° gives a clearance interval [2°, 4°] and clear; 9° gives [-1°, 1°] and uncertain. These bounds are assumptions for the fixture, not measured terrain errors. Equality with either bound remains uncertain. Missing sectors, incompatible datums, malformed bounds and unsupported nearby points cannot establish clearance. Four focused tests pass, including the 359° to 0° seam and rejection of late profile receipt and naive timestamps.

## Evidence and procedure

The [#20 evidence](../../20-elevation-coverage/README.md), checked 2026-12-21T18:19:57.513491+00:00, retains a valid paired St. John's centre pixel from `St_Johns_2020_2-1m`. The output traces its exact item identifier, source properties, asset URLs, raster date, EPSG:3979 footprint and CGVD2013 height reference. The central 1 m pixel is extracted from index [5,5] of the retained 11 by 11 window, with independent DTM/DSM masks and matching affine grids. Its ground and surface elevations are 1.418614 m and 12.282443 m. The 2020 raster date is not an availability timestamp. Buildings and trees remain unresolved; a surface-minus-ground difference does not establish an angular obstruction or its identity.

The lookup uses the original WGS84 query coordinate, so query-location distance is zero. Subpixel projected anchor position was not retained, so distance to the pixel centre is explicitly null. Footprint vertices are in EPSG:3979 metres, not geographic coordinates. No nearby point inherits this evidence. Whitbourne (47.42, -53.55) has no matching retained paired cell: coverage, footprint and distance remain unknown. The western #20 alternative is a different location and is never substituted.

The [#21 coarse comparison](../../21-horizon-mask/coarse.md) supplies free PVGIS profiles for both exact anchors and the [#18 trajectory](../../18-jupiter-track/README.md). The implementation reuses its validated bearing conversion and circular interpolation. Returned bracket elevations and margins are numerical model comparisons only: adjacent samples do not bound intervening terrain. Consequently real `clearance_interval_deg` is null and `actual_clearance` stays unknown. PVGIS vertical datum, terrain edition, observer-height adjustment and refraction are unverified; #18 assumes 50 m ellipsoid observer height. These cannot be combined with CGVD2013 heights without additional evidence.

## Consumer interface and limits

Import `site_evidence(site, latitude, longitude)` or `compare_trajectory(site, latitude, longitude, tracks)` from `poc.map.server.m3.horizon`. The latter returns `site_evidence` and `rows`, preserving UTC and adding `America/St_Johns` display time. Track fields match #21 (`site`, `utc`, `azimuth_deg`, `elevation_deg`, `convention`). Source issue, receipt and validity remain separate; unknown dates are null. Retained receipt must precede the evaluated instant. A historical decision earlier than the target instant requires an additional consumer-side availability check against that decision time.

Map drawers and #394 can consume the same exact-anchor evidence. Preserve unknown clearance, unresolved trees/buildings and height compatibility. `clearance_interval` accepts explicit angular bounds for synthetic or independently validated compatible evidence; callers must supply coverage and datum compatibility flags. It does not derive uncertainty from sampled PVGIS angles. No continuous-window visibility, target-disk result, measured accuracy, access clearance or field validation is supplied. Broader coverage, subpixel distance, actual observer height and calibrated terrain error remain unverified requirements.

Historical retrieval counts and bytes are described in the linked reports; #20 did not instrument total network transfer. This run adds zero external requests and $0 cost. Source attribution remains NRCan / OGL-Canada-2.0 and PVGIS / European Union Joint Research Centre as recorded upstream. No new provider or source-intake change was made.
