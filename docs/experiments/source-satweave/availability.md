# SatWeave availability review

Keep SatWeave as a candidate for satellite context and historical evaluation. Prune its use as a forecast for the observing window. This recommendation for #63 was checked on 2026-12-21, with no provider payload retrieval, spending or measured skill. [Route decisions](dispositions.csv) preserve all three [original routes](routes.csv).

## Documented coverage

The [Google guide](https://developers.google.com/weathernext/guides/satweave), checked 2026-12-21, describes observations, not predictions. There is no future horizon or forecast initialization cycle.

| Route | Documented time coverage and backfill path | Recommendation |
|---|---|---|
| historical-zarr | 2016-01-01 00:00 through 2025-12-31 23:30 UTC, half-hourly, `gs://satweave_1/zarr/2016_to_2025/mosaic.zarr` | Historical only for satellite feature evaluation |
| hourly-zarr | 2026-01-01 onward, hourly, `gs://satweave_1/zarr/2026_to_present/<YYYYMMDDTHHMMSS>/mosaic.zarr` | Keep for recent satellite context |
| local-cache | Only the versions actually retained locally | Fallback for the same eligible observation |

Google describes roughly one-hour latency, not a guaranteed completion deadline. Its guide supplies no retention guarantee, revision history or verified latest populated timestamp. Zarr v3 uses named bands. Reflectance is percent and nighttime values are NaN. Infrared brightness temperatures use kelvin. The Himawari-only 509 nm band cannot support Newfoundland. Historical Americas coverage changes at 2017-07-10 22:00 and 2018-11-14 00:00 UTC. Earlier GOES scans can be three-hourly with missing intermediate slots. Account access requires no request form. CC BY 4.0 applies. The documented Python recipe combines obstore, Zarr and Xarray.

The guide publication date is not established here. Its displayed update date is 2026-11-11 UTC, a documentation date rather than proof of product release or delivery. Earliest availability of the backfilled product to users remains unknown. The [original comparison](README.md) and [service contract](cloud-storage/README.md) preserve field, request, format and cost detail.

## What this means for the study

The archive contains past observations, not historical forecast vintages. A present-day backfill or revised mosaic can support a labelled retrospective experiment. It cannot reconstruct what this system received at a past departure. An object timestamp or forecast model using the same imagery does not supply that missing receipt evidence. No event prediction, static edition or independent nowcast product is established by these routes.

For historical-zarr, reconsider live use only if a newly documented current delivery replaces the dated archive. For hourly-zarr, retain the candidate only while its cadence and measured arrival support the intended contextual use. A requirement for independent half-hours rules out hourly substitution. For local-cache, require the same time, site, band, version and complete receipt manifest. A cache is not a second independent source. Unknown service, catalogue or point-query alternatives remain deferred pending product documentation. No route is rejected merely for lack of evidence.

Neither arbitrary future timestamps nor an array slot prove data exist. Check each requested band and both sampled grid cells. Brightness temperature is not a direct observing-success label, while solar reflectance is inappropriate for this nighttime example. Missing values remain unknown. Coverage percentages for the globe cannot establish local completeness. Shared lineage with WeatherNext requires dependency-aware evaluation.

Account entitlement does not establish free compute, storage or transfer. The existing parameterized USD cost estimate remains the budget boundary, with effective quotas and account charges unresolved. Review attribution and third-party terms before authorized retention or redistribution. No installed or live-tested SDK compatibility is claimed. Opening a lazy Xarray dataset does not establish complete receipt.

## Synthetic departure example

At 2027-01-10 00:00 UTC, or January 9 at 20:30 in America/St_Johns, compare St. John's and Whitbourne for a 02:00 UTC target. The following invented cases are exercised by [availability_check.py](availability_check.py) through [proof.py](proof.py). They are contextual observations, never predictions at 02:00.

| Candidate | Result at midnight |
|---|---|
| Both sites' 23:00 UTC 11200 nm observations received completely at 23:55 | Eligible context under the synthetic maximum age of two hours |
| Same values with missing receipt or receipt at 00:10 | Exclude |
| Revised values received at 00:10 after an eligible original | Original decision unchanged, later cutoff selects revision |
| 20:00 observation, wrong site, wrong band or future 02:00 observation | Exclude |
| Missing site or partial payload | Exclude, even when one site is complete |

The two-hour age threshold is a fixture choice, not a scientifically validated freshness limit. The older proof deliberately models two half-hour slots and demonstrates why hourly data cannot satisfy that request. It does not claim half-hour delivery in 2027. A failed or over-quota route may use an eligible cache, otherwise abstain.

## Handoff and receipt evidence

#24 should determine useful local infrared fields, mask handling and independent outcomes. #25 should audit cadence regimes and coverage gaps before comparison. They should revisit the recommendation if observed latency, cost, rights or local coverage prevents the contextual use, or if held-out evidence shows no incremental value.

Any later authorized capture must retain dataset version, object path and generation or digest, band and original units, coordinate grid and sampled sites, observation validity, source release when documented, actual first complete receipt, revision lineage, quality and missingness, and provenance. Preserve unknown release times explicitly. Forecast initialization and ensemble member are inapplicable. Archive each decision cutoff and selected manifest without overwriting prior revisions. This supplies future replay evidence, not retroactive proof for old decisions.
