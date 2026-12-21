# Avalon elevation coverage audit

Issue #20, parent #4, handoff to #21. Checked 2026-12-21 UTC. These are public illustrative coordinates, not private observing sites or access recommendations. Results are measured raster samples, not field observations or measured observing skill.

The 2024 project footprints intersect both requested boxes but all sampled 2024 pixels are void. The 2020 St. John's project provides valid paired pixels in both regions, including the western alternative. A newer project name does not establish better local coverage.

## Evidence and references

[Observed metadata and derived arrays](observed.json) retain both complete search responses, item IDs, acquisition `datetime`, created/updated fields, polygons, asset URLs, collection licence/datum statements, independent masks and raster grids. Queries used the exact issue boxes with `limit=10`; neither response returned a next link. The `coverage` GPKG and `extent` asset identifiers are retained but those files were not downloaded. Item geometry is not a detailed valid-pixel polygon.

The live [HRDEM collection](https://datacube.services.geo.ca/stac/api/collections/hrdem-lidar) explicitly states CGVD2013, reprojection to Canada Atlas Lambert EPSG:3979 and OGL-Canada-2.0. Read assets confirm EPSG:3979, 1 m grid spacing, Float32 and nodata -32767. Project names UTM21/22 describe original acquisition projects; **these COGs are not UTM grids**. The 2020 raster tag records 2020-07-22; 2024 item datetime records 2024-08-26. Creation/update times are catalogue metadata, not proven first availability. Original survey acquisition ranges and per-pixel dates remain unknown.

Elevation values are interpreted in metres under the [HRDEM mosaic specification](https://download-telecharger.services.geo.ca/pub/elevation/dem_mne/HRDEMmosaic_mosaiqueMNEHR/HRDEM_Mosaic_Product_Specification.pdf), reviewed in [#55 evidence](../source-hrdem/README.md). Raster band unit tags themselves are absent; this interpretation relies on product documentation. Collection-level vertical reference resolves the earlier #55 metadata gap for this collection; it must not be generalized to unrelated assets. No vertical conversion was needed within a same-item pair; CRS, complete affine transform and window grid agree. Unknown/mismatched datums remain rejected.

[NRCan's access guide](https://nrcan.github.io/CanElevation/stac-dem-mosaics/) documents public COG range reading. Attribution: Natural Resources Canada, CanElevation HRDEM, OGL-Canada-2.0, accessed 2026-12-21. No credentials, Requester Pays, account, storage deployment or paid endpoint was used. The catalogue portal was inaccessible through the research browser; the live collection supplies licence evidence instead. No raw raster tiles are retained.

## Two-region matrix

All reported centre values use independently read DTM/DSM masks. Each window is 11 × 11 pixels centred on the pixel containing the coordinate, encompassing approximately ±5 m in projected grid axes. Numbers rounded below; full floats and masks are in the fixture.

| Region / public example (longitude, latitude) | Project | DTM / DSM valid centre | DTM / DSM (m) | DSM − DTM (m) | Outcome |
|---|---|---|---|---|---|
| East centre (-52.71, 47.56) | St_Johns_2020_2-1m | true / true | 1.418614 / 12.282443 | 10.863829 | Surface obstruction candidate |
| East alternative (-52.73, 47.57) | St_Johns_2020_2-1m | true / true | 52.239910 / 52.355965 | 0.116055 | Open-ground-like centre |
| East coastal (-52.62, 47.57) | Both returned projects | false / false | null / null | unresolved | Offshore/coastal void example |
| West centre (-53.95, 47.50) | All three returned projects | false / false | null / null | unresolved | Coverage failure |
| West alternative (-53.90, 47.45) | St_Johns_2020_2-1m | true / true | 19.910212 / 19.975330 | 0.065119 | Tested successful alternative |
| West coastal (-54.10, 47.50) | All three returned projects | false / false | null / null | unresolved | Coastal-area void; cause not classified |
| Both regions, all three points each | Returned 2024 UTM21/22 candidates | false / false | null / null | unresolved | Footprint hit fails pixel test |

The 2020 east centre's 121 paired values span differences 0.042157–19.826104 m. The east alternative spans 0.012005–11.670628 m; moving only a few metres can switch an apparently open centre to an obstruction candidate. The west alternative spans 0–0.131964 m. This is positional sensitivity, not a calibrated error interval. Obstacle identity (tree/building), open-ground classification and shoreline position have not been field verified. The offshore example establishes missing raster data, not measured water height. A void must never be replaced by zero.

Each 11 × 11 window includes offsets in all grid directions; grid directions are not true compass bearings. No distant bearing transects, visibility ray tracing or continuous horizon coverage is claimed. Survey age, canopy transparency/season, construction since 2020, 1 m resampling and geolocation error remain material. No observed negative difference occurs in these valid windows; a synthetic negative explicitly produces review status rather than clipping to zero.

## Handoff to #21

| Scale / condition | Proposed source and resolution | Confidence and panorama requirement |
|---|---|---|
| Nearby trees/buildings, metres to hundreds of metres | Valid same-project 1 m paired DSM/DTM | Sampling supports local candidates only; panorama in every intended target direction, especially east alternative's nearby obstruction |
| Distant ridges | HRDEM where continuous, otherwise `mrdem-30` DTM, 30 m | Coarse terrain only; cannot resolve nearby canopy, fences or narrow gaps |
| Missing masks or incompatible datum in any direction | Abstain on numeric obstruction | Panorama in that direction; all directions at western centre and sampled coastal voids remain unresolved |
| Sea-facing directions | Separate sea-horizon geometry with verified observer height | Do not use voids as zero elevation; panorama and shoreline verification required |

MRDEM search returned item `mrdem`, with DTM, DSM and source assets; metadata is retained. This verifies catalogue discovery only. No MRDEM pixel was read, and its local validity, datum and suitability remain pending. Coarse fallback cannot answer whether a nearby obstacle clears a target. No production horizon or permissions decision is delivered.

## Reproduction and checks

Offline, from repository root:

```sh
python3 -B docs/experiments/20-elevation-coverage/proof.py
```

Expected and observed: PASS, 363 paired valid positions and 1452 unresolved paired positions across 15 paired windows. Synthetic cases additionally reject either independent mask, both masks, unknown or mismatched datum and flag a negative difference. A coincident 58 − 50 example yields 8. These are policy checks, not survey accuracy tests.

Opt-in live rerun, using an isolated temporary environment with Rasterio installed:

```sh
/tmp/terrain20-venv/bin/python docs/experiments/20-elevation-coverage/sample.py
```

The recipe uses standard HTTP for bounded STAC JSON and the provider-recommended Rasterio reader for COG windows. It reads 30 windows across 10 asset opens (121 pixels each, 14,520 uncompressed float bytes returned), plus four JSON responses. Actual network bytes exceed returned pixels because compressed blocks and headers are fetched; request counts/bytes were not instrumented. Never use this returned-byte count as a bandwidth estimate. No bulk download or refresh schedule. Live reruns overwrite the fixture and may change with mutable source assets; review before accepting. Timeout/read errors are recorded, not zero-filled. Installed package versions can be obtained with `python -m pip freeze` in the temporary environment. No repository dependency was added.

Relative local links and JSON shape checked; no CSV introduced. `git diff --check` passed. Remaining real-world checks: obstacle/ground labels, shoreline survey, true-bearing transects, detailed coverage polygons, MRDEM valid pixels and survey error assessment. Keep these pending rather than claiming a complete site horizon or closing parent #4.
