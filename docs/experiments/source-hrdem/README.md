# HRDEM access comparison

Research for #55, parent #50, handoff to #20. Checked 2026-12-21 UTC. Public documentation and synthetic fixtures only; no provider data calls, installations, expenditure or measured forecast skill. Historical source audits remain unchanged.

## Availability recommendation

Keep paired raster access for static context and an identical retained cache as fallback. Defer catalogue and WCS investigation and reject rendered maps for numeric subtraction. The [availability review](availability.md) and [route dispositions](dispositions.csv) explain historical edition limits and the synthetic two-site receipt checks.

## Native service contracts

| Route | Contract and coverage |
|---|---|
| STAC discovery | [STAC folder](stac/README.md): standalone OpenAPI 3.1, bound synthetic examples and opt-in SDK recipe |
| Download, COG window, local cache | [Native raster notes](raster/README.md): format and local sidecar checks; actual TIFF decoding deferred |
| Catalogue, viewer, WCS | [Coverage gaps](raster/README.md): no invented API paths for unverified services or portals |

Original research and terrain proof follow. The shared contract validator passed four bound examples; the root proof also checks recipe default behavior and malformed native shape rejection.

## Recommendation and evidence

Use anonymous STAC discovery followed by paired COG windows through pystac-client and Rasterio. For the simplest baseline, retain a downloaded pair and its metadata locally, then read with Rasterio. Preserve original acquisition projects where edition provenance matters. A cached identical pair is the only equivalent fallback; a coarse model or viewer cannot establish nearby obstruction height. Abstain when the required pixels, common grid, units or vertical datum are unresolved.

NRCan documents `hrdem-lidar`, `hrdem-mosaic-1m`, `hrdem-mosaic-2m`, `hrdem-arcticdem` and `mrdem-30`. COGs permit partial reads; STAC describes assets rather than guaranteeing pixels. The provider recommends Python libraries and also documents QGIS and ArcGIS Pro access. These are documented capabilities, not tested service availability. [NRCan overview](https://nrcan.github.io/CanElevation/stac-dem-mosaics/) (checked 2026-12-21).

The mosaic specification edition 1.1, dated 2022-11-15, describes floating elevation in metres, EPSG:3979 horizontal coordinates and CGVD2013 orthometric heights (EPSG:6647). Its 2 m mosaic includes resampled 1 m projects. Do not transfer these properties blindly to every acquisition project: retain each asset's actual grid and datum evidence. [Mosaic specification](https://download-telecharger.services.geo.ca/pub/elevation/dem_mne/HRDEMmosaic_mosaiqueMNEHR/HRDEM_Mosaic_Product_Specification.pdf) (checked 2026-12-21).

NRCan distinguishes high-resolution partial coverage from national MRDEM coverage and separately identifies LiDAR point clouds. A raster DSM is not raw LiDAR: point classifications and individual returns are lost. [National strategy](https://geo.ca/initiatives/national-elevation-data-strategy/) (checked 2026-12-21). Raw point-cloud processing is not required for this comparison or demonstrated by the fixture.

## Routes and contract

[Machine-readable comparison](routes.csv). `live=limited` means useful static context subject to pixel validation; it does not mean current-night observations. Replay is limited unless an immutable asset and complete receipt evidence were retained. No route promises historical versions or original system receipt.

| Route / identifier | Request or file layout and result | Limits, errors and information lost |
|---|---|---|
| Open Canada catalogue, dataset `957782bf-847c-4644-a757-e383c0057995` | Browser record -> resource links and descriptive metadata; no elevation array | Discovery only. Page inaccessible through research tool on audit date; current rights and links unverified. No numeric coverage conclusion |
| STAC `hrdem-lidar`, project edition | `Client.open(root).search(collections=["hrdem-lidar"], bbox=[-52.8,47.4,-52.6,47.7], max_items=10).items()` -> Item `id`, `collection`, geometry/bbox, properties, assets and links | Follow paging through client; bounded result is not exhaustive. Empty result is unknown coverage. HTTP errors/timeouts stop discovery; no silent default dataset |
| Full downloaded COG pair | Discovered `assets[verified_key].href` -> `edition/dsm.tif`, `edition/dtm.tif`, original item JSON, receipt manifest | Two 2-D floating bands plus masks and georeferencing; full file can be large. Missing/404/corrupt file invalidates pair; immutable local copy enables replay only after its receipt |
| Partial COG windows | Same asset href -> Rasterio `open`, `window`, `read(1, window=w, masked=True)` | Returns rows x columns; bytes read include complete compressed blocks and headers, not only returned pixels. Preserve window transform; no automatic datum alignment |
| Viewer / WMS | Interactive map or documented `GetMap` -> rendered image | Display loses elevation precision, masks and provenance; unsupported for subtraction/replay. Network/UI failures have no numeric fallback |
| WCS mosaic | Documented `GetCoverage` subset, dimensions and CRS must be requested explicitly | NRCan says this access method is intended to disappear; retirement date and present availability unverified. Do not choose as new primary |
| Local retained pair | Same layout as download, with immutable manifest | No network; missing receipt or lost provenance excludes operational replay. Local storage/compute still have costs |

STAC sample shape is a specification sketch, not a captured response: `{id: string, collection: string, geometry: GeoJSON, properties: object, assets: {key: {href: string, type: string}}, links: [...]}`. Inspect actual asset keys instead of constructing filenames. Dimensions, dtype, nodata sentinel/mask and affine transform come from the raster; metadata polygons supply acquisition provenance. Acquisition epoch is static survey context, not forecast validity. Publication cadence is project-driven; precise refresh frequency, latency SLA, rate limits and archive guarantees were not established.

WMS/WCS and migration guidance are documented in [NRCan service instructions](https://download-telecharger.services.geo.ca/pub/elevation/dem_mne/HRDEMmosaic_mosaiqueMNEHR/MNEHR_Mosaique_WCS-WMS_instructions_FR.pdf) (checked 2026-12-21). These distinguish rendered maps from elevation access and include a Rasterio window example. Older `/api/collections/` URLs appear in the mosaic specification; use the current documented `/stac/api/` entry point, without assuming redirects were tested.

## SDK matrix and trace

All checked 2026-12-21. No dependency installed. Provider tutorials were searched first, then the named projects' documentation, repositories and registries. No dedicated provider SDK or generated HRDEM client was established; the provider explicitly teaches standard clients. This negative finding is limited to these sources, not a universal absence claim.

| Route | Package / language / maintainer | Maintenance, licence and coverage |
|---|---|---|
| STAC discovery | pystac-client / Python / stac-utils | [Usage 0.9.1](https://pystac-client.readthedocs.io/en/stable/usage.html), [repository and licence](https://github.com/stac-utils/pystac-client): Apache-2.0; maintained usage documentation. Retrieves and paginates Items, not raster pixels |
| Downloaded tiles, remote windows, local cache | Rasterio / Python with GDAL / Rasterio contributors | [Registry](https://pypi.org/project/rasterio/) reports 1.5.2 released 2026-09-30 and BSD-3-Clause; [repository](https://github.com/rasterio/rasterio). Reads local files and remote COGs; retains CRS/transform/masks. No STAC discovery |
| Catalogue and viewer | Browser; no numeric SDK recommended | Manual metadata/display path; provider tutorial documents QGIS STAC API Browser. Plugin release/licence not audited, so not selected for automation |
| WMS/WCS | Standard OGC clients are candidates | No exact client/version verified here; unsupported for the proposed adapter until service and client are validated. Avoid raw implementation for a retiring path |

Named clients require no service subscription for the documented anonymous route; their open-source licences do not grant rights to provider data. Authentication is not configured in the proposed trace. Paid ArcGIS licensing is outside the selected path; no claim of a free allowance is made.

Documented pseudocode below is **not executed**. [NRCan Python guide](https://nrcan.github.io/CanElevation/stac-dem-mosaics/accessing-stac-with-python/) demonstrates discovery and raster access. Keep `item.to_dict()` and original project metadata beside the raster, because Rasterio alone cannot preserve STAC publication or acquisition attributes.

```python
catalog = pystac_client.Client.open("https://datacube.services.geo.ca/stac/api/")
items = catalog.search(collections=["hrdem-lidar"],
                       bbox=[-52.8, 47.4, -52.6, 47.7], max_items=10).items()
# Select a verified project and asset role, never simply the first match.
# Transform illustrative lon/lat AOI into the actual source CRS first.
with rasterio.open(verified_asset_href) as src:
    window = src.window(*bounds_in_source_crs)
    pixels = src.read(1, window=window, masked=True)
    metadata = (src.crs, src.window_transform(window), src.nodata, src.tags())
# Retain exact item, both asset identities, masks, datum evidence and receipt event.
```

Handle STAC/API failures and Rasterio read failures as unavailable, preserving their diagnostics; reject missing asset roles before reading. No retry loop is specified or tested. Stop on quota/authorization errors. Masked values remain unknown, including a void inside a footprint. [Rasterio window documentation](https://rasterio.readthedocs.io/en/stable/topics/windowed-rw.html) explains block amplification and window transforms. The offline proof tests the proposed downstream policy, not SDK compatibility, real exceptions or network performance.

## Costs and rights

Dry assumptions, 2026-12-21, currency CAD for any future budget: no published provider tariff or billable account requirement was found in the cited guides. This is not a verified unlimited allowance. Anonymous access is documented; registered-free, trial, paid-priority tiers, eligibility, quota reset periods and overage triggers are **unknown/not established**, not zero. No paid tier was invented in the CSV. Stop rather than switch billing if access changes.

Let M = metadata bytes per lookup, T = total bytes for both full rasters, H = headers read, B = compressed block bytes needed for both windows, W = returned window bytes, Q = range requests, P = search pages, V = viewer traffic. All are unmeasured. One lookup covers the required paired data at the illustrative sites; cross-tile sites increase T/B/Q. No actual coverage at St. John's (-52.71,47.56) or Whitbourne (-53.55,47.42) is claimed.

| Route | One lookup requests; read / returned bytes | 30 daily lookups; seven-day retained bytes |
|---|---|---|
| Catalogue | 1+ resource requests; M / M | 30+; 7M |
| STAC only | 1 root + P pages; M / M | 30(1+P); 7M |
| Full pair + discovery | 3+P minimum; M+T / M+T | 30(3+P); 7(M+T) |
| Window pair + discovery | 1+P+Q; M+H+B / M+W | 30(1+P+Q); 7(M+W), plus any block cache |
| Viewer/WMS | unknown requests; V / rendered bytes | 30V traffic; screenshots do not support replay |
| WCS | 1 capabilities + 2 subsets minimum; server bytes unknown / M+W | at least 90; 7(M+W); retirement risk |
| Retained pair | 0 remote after initial fetch; local T / W | 30 local reads; T+manifest if deduplicated, seven-day policy requires refresh or expiry |

For a purely synthetic two-pixel float32 example W=8 bytes; assuming two 512x512 float32 blocks gives 2,097,152 uncompressed bytes before headers/compression, not a provider bill estimate. Compute is O(pixels decoded); runtime, compression, cache, local energy and machine costs are unknown. Future monetary total = requests × request price + network GB × transfer price + retained GB-month × storage price + compute time × compute price. No infrastructure selected; all rates unknown. A 7-day rolling store retains at most seven daily snapshots, but longer replay requires separately approved retention. Static identical assets should be reused rather than refreshed daily.

The [catalogue](https://open.canada.ca/data/en/dataset/957782bf-847c-4644-a757-e383c0057995) and [Open Government Licence](https://open.canada.ca/en/open-government-licence-canada) could not be retrieved by the research browser. Therefore dataset-specific redistribution, attribution and indefinite retention must be confirmed before downloading/publishing provider payloads. Public access alone is insufficient. This PR contains only original synthetic values; SDK licences are independently verified above.

## Mapping to #16 and gaps

[Snapshot proposal](../16-snapshot-time/README.md) has `kind` restricted to forecast/observation. HRDEM is **static context**; a future schema decision is required, not a fabricated forecast. No shared schema changes here.

| Contract fields | Native input / proposed mapping and unresolved evidence |
|---|---|
| provider, product, product_version | NRCan, STAC collection, project/edition ID; preserve mosaic spec edition separately from data edition |
| schema_version, policy_version, snapshot_id | Adapter-generated immutable identifiers; not supplied by STAC |
| grid | Raster CRS, transform, dimensions, resolution, geometry plus vertical datum/height convention from project metadata; missing datum excludes subtraction |
| run, member | Not applicable to static surveys; never invent forecast run or member |
| variable, units | Asset role DSM/DTM, original metres if evidenced; floats and masks; no zero fill |
| valid | Survey acquisition instant/interval and original scale retained separately; applicability to target 2027-01-10 02:00Z is unknown, not a valid-time forecast |
| issued | Product issue date if documented; acquisition epoch is not issue time; otherwise unknown |
| published | Explicit provider publication only; absent field = missing; unclear timestamp semantics = unknown; STAC datetime not automatically publication |
| received, receipt_event | Adapter-generated first complete receipt UTC and immutable event; no historic value inferable from catalogue |
| revision | Project revision ordering only if evidenced; item modification alone insufficient, unknown stays unresolved |
| content_id, checksum | Adapter-generated retained representation identity and checksum (or unavailable), not URL alone; original object may change |
| flags | Void, stale acquisition, incomplete pair, unknown datum, resampling, missing publication, clock conflict; retain native quality metadata |
| rights, retention | Per-asset licence evidence/date and permitted retention; currently unverified, see rights hold |
| decision | Adapter-generated cutoff, manifest, selected/excluded IDs and policy/software revision; immutable for replay |

Store original date strings, precision, time scale and timezone conversion evidence; date-only epochs must not become guessed midnight publication times. UTC joins; display decision 2027-01-10 00:00Z as January 9 20:30 America/St_Johns. No interpolation to the requested 02:00Z target. Actual receipt at 00:10Z cannot enter the earlier decision even if an old survey was used.

## Synthetic verification and handoff

[fixture.json](fixture.json) specifies coincident one-pixel DSM/DTM values, matching synthetic grid and datum, and independently labelled receipt/publication states. It is not a complete #16 record. [proof.py](proof.py) uses only Python's standard library; network terms are inapplicable. Run from repository root:

```sh
python3 -B docs/experiments/source-hrdem/proof.py
```

Expected and observed: PASS for 58-50=8 m; footprint plus void unresolved; unknown/mismatched datum rejection; mismatched grid rejection; 00:10 revision excluded at 00:00 and eligible at equality; missing publication preserved; unknown receipt excluded; unavailable/over-quota primary uses identical eligible cache or abstains. Coarse fallback changes the answer to unresolved. CSV header/shape and local links checked; `git diff --check` passed.

#20 should validate actual coverage/masks, project epoch, datum alignment, rights and service errors before adopting this recommendation. #50 can compare these costs as formulas with explicit unknown rates. Evidence that could reverse selection: withdrawn COG access, verified superior version archive, unavailable paired pixels, or verified incompatible licences. No real subtraction, remote SDK behavior, current vegetation, terrain horizon or observing skill was measured.
