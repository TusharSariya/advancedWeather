# HRDEM availability for departure decisions

Checked 2026-12-21 using public documentation only. Keep project discovery and paired raster access as candidates for static terrain context. Retain an identical local pair for fallback. Prune rendered maps from numeric obstruction calculations and defer WCS. These recommendations do not establish site coverage, live access or forecast skill.

## What time does an elevation describe?

HRDEM provides static survey context, not forecasts, nowcasts or event predictions. Forecast horizon, initialization cycle and hourly validity are inapplicable. Acquisition epochs can differ across projects and mosaic pixels. No documented schedule or delivery latency SLA was established for project publication or corrections. A scheduled refresh cannot substitute for actual complete receipt.

The [mosaic specification](https://download-telecharger.services.geo.ca/pub/elevation/dem_mne/HRDEMmosaic_mosaiqueMNEHR/HRDEM_Mosaic_Product_Specification.pdf), checked 2026-12-21, has a cover marked edition 1.1 dated 2022-11-15 but a release table extending from 1.0 on 2020-12-01 to 1.2 on 2024-08-20. These are document editions, not an earliest or latest available survey. Its DSM represents surfaces including structures and vegetation while DTM represents bare terrain. Preserve this distinction when subtracting coincident pixels.

The [provider overview](https://nrcan.github.io/CanElevation/stac-dem-mosaics/), checked 2026-12-21 with no publication date displayed, lists project LiDAR, 1 m and 2 m mosaics, ArcticDEM and MRDEM-30. They are different products, not independent confirmations. Mosaics may combine or resample acquisitions. ArcticDEM is optical stereo, not a substitute LiDAR pair. MRDEM-30 cannot establish nearby obstruction heights. Neither nominal resolution nor an intersecting footprint establishes valid coverage at either example site.

Earliest/latest acquisition dates, historical edition completeness, deletion periods and missing projects are unknown from these documentation checks. There is no verified historical forecast archive because this is not a forecast source. Past survey editions are not observations of the example night. A current rebuilt mosaic can support retrospective terrain analysis but cannot establish what was available at an earlier departure.

## Route decisions and backfill

[dispositions.csv](dispositions.csv) joins all seven unchanged [routes.csv](routes.csv) entries. Recommendations apply to the purposes below.

| Route | Disposition and purpose | Backfill and reconsideration |
|---|---|---|
| Catalogue | Deferred for project metadata discovery | Portal record remains inaccessible through the research tool. Revisit when resource links, edition history and rights can be verified. |
| STAC | Keep for project discovery | Search `hrdem-lidar` by bounding box through `Client.open(...).search(...).items()`, following all pages. Retain Item ID, collection and asset keys. Reconsider if required paired assets are absent. |
| Download | Keep for retained numeric terrain | Follow returned DSM/DTM asset hrefs and retain full COGs plus project metadata. No constructed version URL or historical-version endpoint is verified. Revisit if immutable editions or rights cannot be retained. |
| COG window | Keep for bounded numeric terrain | Open the same discovered hrefs with Rasterio and retain windows, masks and transforms. Remote blocks can exceed returned bytes. Revisit after actual block costs or missing pixels are known. |
| Viewer/WMS | Rejected for numeric obstruction subtraction | Rendered maps lose numeric elevation evidence. Reconsider only for a separate visual browsing purpose. No screenshot can backfill a paired raster. |
| WCS | Deferred for numeric terrain | The February 2025 version 2.0 service guide anticipates retirement and recommends STAC/COGs. Current operation and retirement date remain unverified. Revisit only if a required gap cannot be filled by COGs. |
| Local cache | Fallback for exact retained terrain | Read the same pair and immutable receipt manifest locally. Missing files, provenance or receipt require abstention. Revisit when retention and identity are demonstrable. |

The [Python guide](https://nrcan.github.io/CanElevation/stac-dem-mosaics/accessing-stac-with-python/), checked 2026-12-21 with no publication date displayed, documents pystac-client discovery and Rasterio raster reads. STAC JSON is discovery metadata, COG is numeric GeoTIFF, and a local sidecar is required to retain receipt evidence. Decoder success is not archive completeness. The [February 2025 service guide](https://download-telecharger.services.geo.ca/pub/elevation/dem_mne/HRDEMmosaic_mosaiqueMNEHR/MNEHR_Mosaique_WCS-WMS_instructions_FR.pdf) documents WMS display, WCS access and download through STAC. These are access paths to the same underlying data.

Use the [existing cost and SDK comparison](README.md#costs-and-rights) for dry formulas and entitlement limits. No provider tariff, unlimited quota or historical retention entitlement was verified. Anonymous documentation does not establish unrestricted redistribution. The [catalogue](https://open.canada.ca/data/en/dataset/957782bf-847c-4644-a757-e383c0057995) failed again on this audit, so confirm dataset rights before payload collection. No account, payload request, installation or expenditure occurred.

## Synthetic two-site replay

The decision is 2027-01-10 00:00 UTC, January 9 at 20:30 in America/St_Johns, for target 02:00 UTC. The [proof](proof.py) extends the existing [fixture](fixture.json) with separate synthetic site aliases for St. John's and Whitbourne. No real pixel coverage is asserted.

For both sites, version A received at 23:50 gives 58 minus 50 equals 8 m on one known grid and datum. Version B received at 00:10 changes the synthetic surface to 60 m. The midnight replay remains 8 m at both sites, while the later replay gives 10 m. Missing receipt excludes that site and therefore the paired comparison. A wrong site identity, void, unknown datum or explicitly unsuitable acquisition also stops the comparison. Unsuitable acquisition is an explicit synthetic flag, not a claimed universal terrain expiry period. Old vegetation may be inappropriate even when terrain remains useful.

Retain acquisition interval, edition, source issue/publication when known, first complete receipt, revision ordering evidence, content identity, DSM/DTM roles, grid, masks, units, datum, site/window coordinates and original provenance. Missing publication remains unknown and cannot be reconstructed from acquisition date. Forecast member and initialization are inapplicable. Record suitability decisions and the departure manifest. Receipt of both rasters and metadata must be complete before eligibility. Preserve old bytes when a revised href changes content.

#20 receives the static coverage and datum checks. #50 receives seven route recommendations. Exact historical replay remains limited to retained evidence, while field verification of vegetation, coverage and rights could change the recommendation. Run `python3 -B docs/experiments/source-hrdem/proof.py` offline. Tests cover table integrity and actual cutoff selection, not real TIFF decoding, provider latency or measured observing performance.
