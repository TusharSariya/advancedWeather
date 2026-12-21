# MRDEM route comparison

Checked 2026-12-21 UTC for #59, parent #50; handoff to #20 and #21. Documentation research and synthetic checks only; no provider data requested, packages installed or measured forecast skill. Recommended live terrain fallback: discover MRDEM with PySTAC-Client, then use Rasterio window reads of DTM and source COGs. For replay use an immutable previously received local subset; abstain without receipt evidence. This does not certify trees, access or a clear horizon.

## Evidence and routes

All references below checked 2026-12-21. [NRCan overview](https://nrcan.github.io/CanElevation/stac-dem-mosaics/) documents `mrdem-30`, STAC and COG window reads. [Product specification 1.2, 2025-06-20](https://download-telecharger.services.geo.ca/pub/elevation/dem_mne/MRDEM_MNEMR/CanElevation-MRDEM-Product-Specifications.pdf) documents 30 m, EPSG:3979 horizontal coordinates, CGVD2013 orthometric metres, floating elevations, -32767 voids, and source codes 1 (adjusted GLO-30), 5 (blend), 10 (HRDEM). Source zero is void. Preserve seams rather than smoothing them silently. Registration must be read from the actual transform and GeoTIFF tags; centre/corner registration and exact dtype remain unverified. Version 1.2 corrects a 1–3 pixel offset. Original acquisition varies by source; edition is not acquisition time.

| Route | Shape and handling | Recommendation |
|---|---|---|
| STAC discovery | JSON FeatureCollection: item id, collection, geometry, properties, assets and next links; follow pagination, bound result count; metadata is not elevation | Supported discovery; save original JSON; missing asset or conformance is a stop |
| Direct COG window | Raster bands × rows × columns, native transform/CRS/nodata plus source raster; block reads can exceed requested pixels | Primary numeric route; retain mask and native resolution |
| Whole COG download | Same numeric content, large national object; no pagination, potentially large transfer | Documented but discouraged; no advantage for two sites |
| VRT mosaic | XML referring to remote rasters; dependent assets can change | Documented equivalent; freeze every dependency for replay |
| WMS | Rendered image, dimensions and styling; loses raw heights, masks and source detail | Display only; unsupported numerical fallback |
| WCS/subset service | Specification mentions WCS projections but no verified current numeric request contract here | Unknown; do not substitute an invented endpoint |
| Local retained subset | GeoTIFF plus immutable metadata manifest | Fallback only when pre-cutoff receipt, coverage, datum and version pass |

[Usage guide](https://download-telecharger.services.geo.ca/pub/elevation/dem_mne/MRDEM_MNEMR/CanElevation-MRDEM-Usage-Guide.pdf) gives Rasterio extraction and COG/VRT resources. Its example uses `datacube-prod-data-public.../store/elevation/mrdem/mrdem-30/`; appendix uses `canelevation-dem.../mrdem-30/`. No retirement or equivalence test was performed. Resolve returned asset links, never silently rewrite hostnames. [Official catalogue](https://open.canada.ca/data/en/dataset/18752265-bda3-498c-a4ba-9dfe68cb98da?wbdisable=true) lists VRTs and WMS wrapper. WMS URL differs from specification `/ows/mrdem`; current capabilities remain untested. Static updates are irregular; no latency SLA, complete edition archive, numeric rate cap or reset period was established in these documents. Timeouts, 429, 5xx, missing assets and malformed masks must return unavailable, never zero height. Use bounded retries only in a separately authorized implementation.

## Clients checked

No dedicated provider SDK found in NRCan overview, linked Python guidance or usage guide. Provider guidance instead recommends standard clients. No generated provider client was established; raw HTTP is unnecessary for the documented routes.

| Route/client | Maintainer, licence, maintenance evidence | Coverage, authentication and cost |
|---|---|---|
| STAC: Python pystac-client | stac-utils; Apache-2.0; [0.9.1 registry release 2026-10-20](https://pypi.org/project/pystac-client/), [repository](https://github.com/stac-utils/pystac-client) | Retrieval of metadata, not raster; anonymous here; library free, service terms separate |
| COG/VRT/local: Python Rasterio | rasterio organization; BSD-3-Clause; [1.5.2 registry release 2026-09-30](https://pypi.org/project/rasterio/), [repository](https://github.com/rasterio/rasterio) | GDAL-backed remote window retrieval and local decoding; anonymous HTTPS; native dependencies, no service subscription implied |
| WMS / candidate WCS: Python OWSLib | geopython; [repository and licence](https://github.com/geopython/OWSLib), [registry maintenance history](https://pypi.org/project/owslib/); exact pin/licence review pending | Protocol retrieval, not MRDEM numeric support; anonymous candidate; not recommended for calculation |

Documented pseudocode, not executed: `Client.open(root).search(collections=['mrdem-30'], bbox=[-53.56,47.41,-52.70,47.57]).items()`; preserve each `item.to_dict()` and chosen asset href. [Client documentation](https://pystac-client.readthedocs.io/en/stable/usage.html) describes conformance and retries. Stop on unsupported search rather than overriding conformance. Transform illustrative east-positive lon/lat St. John's (-52.71,47.56) and Whitbourne (-53.55,47.42) to asset CRS; `rasterio.open(href)`, `src.window(*projected_bounds)`, `src.read(1, window=window, masked=True)`. Save `src.meta`, tags, window transform, units, mask and matching source codes. The usage guide demonstrates this path. Catch read errors and keep provenance outside arrays. Do not confuse resampling to a smaller pixel with improved source resolution. Actual network errors, registration and library interoperability are untested.

## Dry cost and rights

Planning assumptions, not measured prices, dated 2026-12-21; currency CAD. Anonymous documentation examples need no billing account; no registered, limited-free, trial-credit or paid MRDEM tier was verified. No monetary fee is documented for these public routes, but no enforceable zero-cost or unlimited quota promise was established. Stop if billing or access terms change. Local compute, disk and network costs depend on the user's environment.

Let M be discovery response bytes, H header bytes, B compressed blocks read, U decoded window bytes, F complete object bytes, V VRT bytes, I rendered image bytes. For two sites DTM+source, let R be all HTTP requests (including discovery/pages and headers). One daily lookup returns U locally but transfers M+H+B; provider bytes scanned are unknown. Thirty daily cold lookups cost 30R requests, 30(M+H+B) transfer; seven-day retained subsets use 7U plus manifests. Warm static caching can reduce this, but assume no savings until tested.

| Route | One / 30 lookups | Seven-day retention | Compute / overage |
|---|---|---|---|
| STAC | P requests, M / 30M bytes | 7M | JSON parsing; P and rate cap unknown |
| COG windows | R requests, M+H+B / 30(M+H+B) | 7U + metadata | Decompression; block layout unknown |
| Whole download | >=1 per asset, F / 30F | 7F | Disk/network dominated |
| VRT | dependencies add to R, V+H+B / 30(V+H+B) | subset 7U; full snapshot size unknown | Same numeric processing, more dependencies |
| WMS | capabilities + image, I / 30I plus metadata | 7I | Server render compute unknown; no numeric answer |
| WCS | Unknown requests and bytes | Unknown | No verified service contract |
| Local subset | 0 remote requests; U / 30U local read | 7U | Local compute only; network terms inapplicable |

Illustrative budget only: choose U=2 sites ×100×100 pixels ×(4-byte elevation +1-byte source)=100,000 bytes, or 700,000 bytes retained; masks and manifests extra. This is not an actual dtype or block-size claim. Price formula is requests × request price + transfer GB × egress price + storage GB-month × storage price + compute hours × rate; all remote rates and overage triggers unresolved, no spend authorized. Seven-day deletion limits older replay unless approved immutable evidence is retained elsewhere.

Rights verification remains a blocker: the [Open Government Licence page](https://open.canada.ca/en/open-government-licence-canada) failed retrieval during this audit. Specification contains upstream attribution. Do not infer unrestricted redistribution from public access; confirm exact asset licence, attribution and storage rights before retaining provider samples. Synthetic fixture has no provider content.

## Mapping to #16

[Time contract](../16-snapshot-time/README.md) currently admits forecast/observation only. MRDEM is static context: a schema extension requires separate approval, not mislabelling as forecast.

| Contract fields | MRDEM mapping / explicit gap |
|---|---|
| provider, product/version, variable, units | NRCan; mrdem-30 DTM/source; actual asset edition unknown until evidenced; orthometric elevation m / categorical source |
| grid | CRS, transform, dimensions, datum, footprint from raster; registration and exact coverage unknown until read |
| run, member, valid | Not applicable to static context; acquisition epoch separate; requested 02:00 UTC is decision target, not DEM validity |
| issued, published | Edition date is not publication instant; absent native timestamp = missing, unestablished meaning = unknown |
| received, receipt_event | Adapter-generated first complete receipt UTC and immutable event; never use STAC datetime as receipt |
| revision, content_id, checksum | Retain evidenced edition ordering, immutable payload ID and digest; mutable href insufficient; unresolved revision remains unknown |
| flags | Preserve nodata/source/seam; add coarse_fallback and unknown_nearby_obstruction; no calibrated confidence implied |
| rights, retention | Exact licence and policy pending; preserve source attribution and retrieval date |
| schema_version, policy_version, snapshot_id, decision | Adapter-generated identifiers, cutoff, manifest, selected/excluded IDs and software version; not native fields |

Known UTC receipt supports the cutoff only; unknown receipt abstains. Static missing issue handling needs an explicit policy beyond #16's forecast rule. Never fabricate issue time to pass it.

## Offline evidence and handoff

[fixture.json](fixture.json) is a synthetic specification, not real coverage. [proof.py](proof.py) checks 52 m with 30 m fallback label, water void, tree uncertainty, late revision at 00:10, unknown receipt, outage/quota fallback and unavailable cache. It also validates CSV shape and local links. Run `python3 -B docs/experiments/source-mrdem/proof.py` from repository root. Expected and actual: PASS. `git diff --check` passed. No remote success or field validation claimed.

#20 should verify exact asset edition, masks, registration, seam and licence for both illustrative points under its own authorization. #21 should use valid coarse terrain only for distant horizons and retain unknown nearby obstruction. A validated numeric subset service or better immutable archive could reverse the route choice. Parent #50 receives [routes.csv](routes.csv); outstanding rights, quotas, current endpoint compatibility and static schema gaps remain explicit.

## Native contracts and recipes

| Independent interface | Artifact | Scope |
|---|---|---|
| NRCan STAC | [STAC](stac/README.md) | GET search, native item/assets, synthetic success/error/empty examples, opt-in PySTAC-Client |
| Public file distribution | [Files](files/README.md) | Documented COG/VRT GETs, binary boundary, local decoded sample and Rasterio recipe |
| Local subset | [Files local reader](files/recipes.py) | No HTTP API; tested synthetic sidecar |
| WMS and WCS | [Coverage gaps](files/README.md) | Display-only / unverified numeric contract; no invented operations |

Original evidence and proof above are preserved. These selected OpenAPI 3.1 profiles are research artifacts, not provider-issued specifications or exhaustive validation. Build with `python -B docs/experiments/source-mrdem/generate.py scripts/source_contracts`; validate with `python -B scripts/source_contracts/validate.py docs/experiments/source-mrdem/stac docs/experiments/source-mrdem/files` using the shared validator environment. Those shared scripts are on master; for this older branch use a read-only temporary extraction of master's scripts without merging or copying them into this PR. Shared validation passed both services (3 STAC body examples; binary file examples checked separately). Root proof additionally checks native examples, malformed shapes and blocked network recipes.

## Availability extension

Keep MRDEM as coarse static terrain context. The [availability review](availability.md) separates editions from historical receipt evidence and explains route pruning. [Dispositions](dispositions.csv) preserve all seven route identities. The offline proof now checks two-site cutoff and recommendation integrity.
