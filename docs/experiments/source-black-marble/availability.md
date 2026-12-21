# Black Marble availability review

Keep LAADS as a candidate for historical lighting context, use Earthdata discovery as a fallback, and defer subsetting. Prune Black Marble from the future-weather input path. It measures upward radiance and supplies no forecast horizon, forecast step, initialization cycle or event prediction. This recommendation for #87 and #26 was checked on 2026-12-21 using public documentation and synthetic evidence only.

## Coverage and timing

The [NASA Collection 2 guide](https://landweb.modaps.eosdis.nasa.gov/data/userguide/BlackMarbleUserGuide_Collection2.0_20241203.pdf), published October 2024 with a December 3 filename, describes daily observations starting January 2012 and continuing to its publication. The [NASA training presentation](https://appliedsciences.nasa.gov/sites/default/files/2023-05/Day1_P6_Eng.pdf), hosted May 2023, gives January 19, 2012 as the daily record start. Neither establishes the latest complete Collection 2 granule on this review date. Retention guarantees, local gaps and the first publication date of each reprocessed granule remain unknown. Historical observations are not historical forecast vintages.

Daily temporal resolution is an observation-day grouping, not hourly predictions. Gap-filled radiance inherits the age of the last high-quality retrieval. It is not a new observation on each labelled day. Collection 2 differs from earlier collections, including floating-point radiance and fill semantics described in the [existing report](README.md). Never join editions solely on observation date. Monthly A3 and yearly A4 composites are separate retrospective products, not substitutes for A2 daily values. VJ1 identifies a different satellite and must not silently replace VNP.

The guide distinguishes retrospective LAADS processing from LANCE near-real-time streams with about three hours latency. That estimate is not a delivery SLA for the selected LAADS VNP46A2 route. No fixed daily release clock or bounded LAADS processing lag was established. Earthdata discovery adds indexing delay of unknown duration. Subset job delay is unknown. New observations can arrive daily, while processing and reprocessing issue times vary. Actual complete receipt must be recorded separately from a nominal observation date or processing timestamp. The product page was inaccessible through the research browser, so the accessible NASA guide was used instead.

## Routes and pruning

The [dispositions](dispositions.csv) match all three unchanged [route entries](routes.csv). No additional independent observation source is created by a discovery service.

| Route | Disposition and purpose | Backfill and limits | Reconsideration |
|---|---|---|---|
| LAADS archive, registered | Historical only for upward-radiance context | Discover VNP46A2 Collection 002 for the UTC observation day and tile, then fetch the exact returned archive resource through the [file contract](laads/README.md). Preserve HDF5 and processing identity. | Verify local pixel QA, age and permitted download costs before collection. Reconsider current context after measured receipt lag. |
| Earthdata search, anonymous search and registered download | Fallback for discovering the same historical granules | [CMR contract](cmr/README.md) uses short name, version, temporal interval and bounding box. Follow returned download links. `earthaccess.search_data` and `download` are candidate client methods, not tested here. | Confirm Collection 002 support and that download metadata retains original processing identity. |
| Subset services, access unknown | Deferred for reduced-transfer context | Exact collection support, endpoint, retained QA and source age are unknown. No defensible backfill recipe yet. | Require a documented service and a parity check against full granules. |

LAADS documents bearer-token file access in its [quick start](https://ladsweb.modaps.eosdis.nasa.gov/tools-and-services/api-v2/quick-start-guide/). The [CMR API reference](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html) documents discovery and pagination. These living references were checked 2026-12-21, with publication dates unspecified. Preserve resource identifiers rather than guessing filenames. HDF5 readers decode downloaded files but do not establish entitlement or retrieve data. Provider charges, quotas, retention and redistribution terms must still be confirmed for the selected operation, as must local compute and storage costs. The original report supplies the dry budget and client limitations. No credential, dataset or billable metadata request was made.

## What an honest replay needs

Archive backfill can reconstruct lighting history. It cannot establish what this system received before departure. Record collection, platform, granule identifier, processing version and time, publication when known, first complete receipt, checksum, observation interval, site and grid extraction, SDS identity, raw value, units, scale, fill, quality flags and retrieval age. Preserve revisions immutably. Ensemble member is inapplicable. Missing publication remains unknown, while missing receipt excludes strict replay.

For the synthetic 2027-01-10 00:00 UTC decision, target 02:00 UTC, both St. John's and Whitbourne use a January 9 labelled context pixel received at 23:00 UTC, with retained three-day source age. Neither pixel forecasts the target. The fixture declares raw 20, scale 0.1 and fill 65535, unlike native Collection 2 floating-point radiance. A revision received at 00:10 cannot alter the midnight result. Unknown receipt, wrong product, missing site, failed QA, or age beyond the example's seven-day context policy withholds the paired comparison. Seven days is a synthetic policy, not a NASA recommendation or validated freshness threshold.

[proof.py](proof.py) exercises these cases through [availability_check.py](availability_check.py), retains the original scaling and fill tests, and validates recommendation parity including reordered rows and malformed tables. All results are synthetic, with no claim of observed sky brightness, forecast skill, current coverage or live SDK fidelity.

Handoff to #26 and #50 is historical lighting context with explicit age and receipt evidence. Adoption needs permitted payload validation, local coverage and measured latency. A future sky-brightness prediction would additionally require atmospheric propagation and field calibration under separately approved work. There is no useful forward forecast range in these selected products.
