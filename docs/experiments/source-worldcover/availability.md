# WorldCover availability review

Checked 2026-12-21 for #86. Keep WorldCover as historical land-cover context for #21, with a retained Map tile as the baseline. Prune rendered imagery from numerical class ingestion. A tree class suggests a possible obstruction but supplies neither canopy height nor current sky clearance. The [recommendations](dispositions.csv) cover all six unchanged [routes](routes.csv).

## Forward coverage and historical editions

There is no forecast, nowcast or event prediction, hence no forecast horizon, valid-time step, initialization cycle or daily run time. Annual reference epochs describe retrospective classification, not an annual delivery promise. The [provider release announcement](https://esa-worldcover.org/en/release-worldcover-map-2021) dates v200 for 2021 to 2022-10-28 and the earlier 2020 release to October 2021. Thus delivery followed the reference year, rather than preceding an observing night. Exact release hour, per-route ingestion lag and first complete receipt remain unknown. No next-edition schedule or delivery SLA was established.

The [provider overview](https://esa-worldcover.org/en/about/about) confirms these two releases. Earliest and latest documented map epochs in this review are 2020 and 2021. These are static editions, not historical forecast vintages or daily observations. No continuous 2022–2026 map coverage, archive completeness, correction ledger or guaranteed retention duration was established. Retrieving an old map today is backfill, not evidence that this project possessed it before a past departure. Preserve the original receipt and bytes to support exact replay.

## Route decisions

| Route | Disposition and useful data | Backfill and limit |
|---|---|---|
| public-map | Keep for categorical static context | Use the documented v200/2021/map object namespace and verified tile filename through the [download contract](download/README.md). COG acquisition and local Rasterio preserve native classes and masks. No InputQuality in this baseline. |
| terrascope | Deferred for quality-aware static context | Registered catalogue download using terracatalogueclient. Establish the exact collection identifier, Map and InputQuality pairing and completeness before adoption. |
| viewer-wms | Rejected for numerical class ingestion | Display remains useful for human inspection. Rendered RGB cannot supply a reliable original class or quality record. Reconsider only a documented numeric retrieval interface with identity and mask. |
| zenodo-esa | Fallback for recovering an edition | Follow the provider's versioned DOI citation for v200 or v100, then select the appropriate archive and tile. Compressed sizes and current file availability unverified. |
| earth-engine | Deferred for hosted point extraction | `ESA/WorldCover/v200`, Map band, via official Python/JavaScript client. [Computation contract](earth-engine/README.md) retains a static sidecar. Verify project eligibility, quotas and provenance before use. |
| local-cache | Keep for repeat lookup and strict replay | Retain original file and sidecar with complete receipt and checksum. No remote refresh cadence applies. A cache miss cannot be repaired retroactively by a later fetch. |

The [provider access guide](https://esa-worldcover.org/en/data-access), undated and checked 2026-12-21, documents the delivery families and CC BY 4.0 attribution. Map tiles use a 3-degree grid. Annual composites have different bands and layouts and are not class-map substitutes. Map v100 and v200 use different algorithms, so their difference is not solely land-cover change. Mirrors are not independent evidence.

The [Earth Engine catalogue](https://developers.google.com/earth-engine/datasets/catalog/ESA_WorldCover_v200), checked 2026-12-21 with publication date unstated, describes 10 m nominal classes and a 2021-01-01 to 2022-01-01 dataset interval. That interval is not the platform's ingestion date. Map is the class band, not height. Hosted extraction can omit source metadata unless retained separately. Local quality and nodata remain unknown until native metadata is inspected.

The [v200 archive DOI](https://doi.org/10.5281/zenodo.7254221) and [v100 DOI](https://doi.org/10.5281/zenodo.5571936) are identified by the provider. Direct Zenodo inspection failed in this review, so no archive listing or availability was verified. Global nominal coverage does not establish usable pixels at either illustrative site. All routes inherit the edition's epoch, while their actual receipt and transfer completeness must be measured separately.

## Receipt and revision example

At 2027-01-10 00:00 UTC, target 02:00 UTC, use synthetic St. John's (-52.71, 47.56) and Whitbourne (-53.55, 47.42) pixels. The [proof](proof.py) uses the existing synthetic fixture and generates two site-specific records. It selects v200/2021 Map received at 23:00 UTC. A changed class received at 00:10 is excluded from the midnight decision and selected only at the later cutoff. Unknown receipt, incomplete receipt, wrong site, v100, wrong epoch and a non-Map band cannot satisfy that selection. A no-data pixel remains unknown.

The timely v200 record is eligible only as historical context. Its age makes it inappropriate as evidence of current vegetation height or clearance on the target night. No freshness threshold can turn this static map into a forecast. The proof rejects that requested use explicitly, and preserves the earlier result after a late revision. All class values and times in this exercise are synthetic, not field observations.

For future authorized capture, record edition, epoch, publication date and precision when known, object or asset identifier, checksum, band, legend, CRS, pixel location, mask, quality provenance, first complete receipt and every revision. Keep source release distinct from adapter receipt. Store decision cutoff and intended context use. Forecast validity and ensemble member are inapplicable. Retain original bytes where rights allow, because a replacement under the same edition must not overwrite replay evidence.

## Handoff and remaining limits

#21 receives a potential obstruction class, never a height or calibrated probability. The [existing report](README.md) retains client details, cost formulas and contract limitations. Anonymous data licensing does not remove storage, compute or transfer charges. Terrascope registration and Earth Engine project eligibility are separate entitlements. Effective quotas and monetary bounds remain unverified. This review made no dataset requests, installed no client and incurred no cloud spend.

Keep two routes, retain one archive fallback, defer three hosted route-tier entries and reject one rendered route for numerical ingestion. Reconsider when native pixel and quality validation, documented newer editions, retained receipts, bounded costs or a demonstrated hosted advantage change the evidence. No forecast skill, live accessibility, archive completeness or 2027 land-cover accuracy was measured.
