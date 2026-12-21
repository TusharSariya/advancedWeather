# Two-site WeatherNext 3 summary comparison

Issue #197, parent #1. Documentation checked 2026-12-21 UTC. Proposed research ranking, not provider access, measured forecast skill or billing evidence. Reuses the [#51 contracts](../source-wn3/README.md), [#14 budget](../14-weather-read-budget/README.md) and [availability rule](../../decisions/0001-forecast-availability.md) without changing them.

**Try eligible noncommercial Earth Engine first for a quick summary.** BigQuery is second when SQL access and remaining allowance are verified; canonical statistics Zarr is third for interactive convenience but first for an auditable, generation-pinned summary extract. Unknown allowance means hold every live route pending entitlement and a bounded cost review. None supplies paired-site probabilities.

## Matched request and fidelity

Request latitude first: St. John's (47.56,-52.71), Whitbourne (47.42,-53.55). Synthetic selected centers are (47.6,-52.7) and (47.4,-53.6); the latter uses the #14 tie convention. Actual coordinate arrays and tie rules must replace these assumptions. Zarr may represent negative longitudes modulo 360. Geometry constructors use longitude first. No interpolation or regional average is intended.

Run: 2027-01-09 12:00 UTC. Leads 12,13,14 hours yield 2027-01-10 00:00,01:00,02:00 UTC. Decision cutoff is 00:00 UTC, displayed as 2027-01-09 20:30 America/St_Johns. Source release remains unknown separately from simulated complete receipt (19:50 Zarr, 20:20 BigQuery, 20:25 Earth Engine). These are future synthetic timestamps, not observed delivery. Target delivery for this synoptic run is 19:45 storage and 20:10 summary services; actual receipt governs eligibility. [Schedule](https://developers.google.com/weathernext/guides/dissemination).

Select `total_cloud_cover_mean` and `total_cloud_cover_p50` on the 0.1-degree surface grid. Both use dimensionless fraction units, displayed as percentage by multiplication by 100, preserving null and zero. Median is a marginal statistic, not a representative member. [Model variables](https://developers.google.com/weathernext/guides/models).

| Route | Selector and SDK | Simulated native result and fidelity |
|---|---|---|
| Canonical statistics Zarr | `gs://weathernext_3_0_0_statistics/zarr/predictions.zarr`, `res_0p1`; xarray/Zarr v3/obstore; select init_time, lead_time 12–14 h and paired lat/lon indexers; select both named variables | Decoded xarray selection represented as JSON rows, explicitly not storage wire JSON; actual wire is binary shards. Check group readiness, finite lead coordinates and pinned generations. |
| BigQuery | `google-cloud-bigquery`; linked `weathernext_3_0_0_0p1deg`; WHERE init_time matches, UNNEST(forecast) f, f.hours IN (12,13,14); project f.time, geography and both f.total_cloud_cover fields | REST schema.fields plus rows.f/v, completion and pagination. Fixture projects all columns as STRING; real typed SDK rows depend on SQL. Spatial filter plus deterministic nearest-cell choice must match the specified centers. |
| Earth Engine | `earthengine-api`; `projects/gcp-public-data-weathernext/assets/weathernext_3_0_0_0p1deg`; filter start_time and forecast_hour 12–14; select both bands; sample two points on the native projection | value:compute result wrapping computed FeatureCollection properties. Export is unnecessary for six rows. Masks remain null; preserve start/end/ingestion properties and actual selected pixel centers. The #51 illustrative scale alone does not prove pixel equivalence. |

Use the [storage recipe](../source-wn3/cloud-storage/README.md), [SQL recipe](../source-wn3/bigquery/README.md) and [EE recipe](../source-wn3/earth-engine/README.md) as operation contracts, changing the illustrative run, leads and selected statistics as above in any separately approved pilot. This experiment executes no SDK or cloud calls.

## Coverage, access and cost comparison

| Route | Access and archive | Bounded proposed workload; unknowns |
|---|---|---|
| Zarr statistics | Registered/entitled access; statistics is distinct from Requester Pays ensemble storage. Canonical history has four synoptic starts/day in 2024–25, hourly from 2026. | One run, two variables, two sites, three leads. Reserve at most 100 requests including metadata/indexes/retries, 64 MiB transfer and 128 MiB local memory; abort on full-shard fallback. Actual chunk layout, compressed sizes, client amplification, applicable transfer/compute prices unknown. #14 ensemble byte counts cannot be copied to statistics. |
| BigQuery | WeatherNext listing subscription and usable billing project; 2024–25 eight starts/day, hourly from 2026. | One dry run, at most one query, 10 status/result calls, one result page capped at 64 KiB, maximum_bytes_billed 1 GiB (proposal). Scan estimate and account allowance unknown; do not submit if unknown or above cap. A six-row result does not bound scanned bytes. |
| Earth Engine | Registered project, API permissions, WeatherNext entitlement, verified noncommercial eligibility or approved commercial billing; same archive start coverage as BigQuery. | One interactive compute with six features and two bands; at most one retry, 64 KiB result and 128 MiB local memory. No export, cloud destination or background polling. Server compute and effective quota unknown; timeout is failure, not an empty forecast. |

Primary route documentation: [Zarr](https://developers.google.com/weathernext/guides/gcs), [BigQuery](https://developers.google.com/weathernext/guides/bigquery), [Earth Engine](https://developers.google.com/weathernext/guides/earth-engine). Both summary services ingest statistics, so agreement is not independent forecast evidence. Published archive coverage does not prove gap-free retention or original availability.

[BigQuery pricing](https://cloud.google.com/bigquery/pricing) documents the first 1 TiB/month of on-demand query processing as free; remaining shared allowance is unknown. Cap scan and review ancillary charges separately. [Earth Engine access](https://developers.google.com/earth-engine/guides/access) requires project registration and permissions; noncommercial eligibility must be confirmed, not inferred from a research label. No verified price or quota is claimed for this account. Statistics storage being non-Requester-Pays is not a guarantee of zero end-to-end cost.

Proposed cadence: four fresh runs/day for 30 days (120 requests for a forecast extraction, not 120 underlying API calls). Route ceilings multiply by 120; Zarr therefore reserves up to 12,000 calls and 7.5 GiB. BigQuery at the proposed scan cap reserves 120 GiB plus status calls; EE at most 240 compute attempts. These are independent alternatives, not authority to run all three. Retain selected local output for seven days (28 extracts, at most 1.75 MiB at 64 KiB each), one-run cache, no cloud copies. Verify dataset retention/redistribution terms before collection. Guaranteed provider retention, actual RAM, retry overhead and prices remain unresolved. Unknown cost or quota blocks execution even below a numerical ceiling.

## Ranking and handoff

| Use case | Ranking | Evidence that changes it |
|---|---|---|
| Quick forecasts | 1 eligible EE interactive; 2 BQ with verified allowance; 3 canonical statistics | Measured latency, access failure, pixel mismatch, quota or scan costs can reverse the order. |
| Replay of summaries | 1 generation-pinned Zarr with captured receipt; 2 BQ retained result; 3 EE retained result | Exact version and first-complete-receipt evidence outweigh this convenience ranking. BQ/EE rank ahead for 2024–25 interim starts absent in canonical. No route qualifies for strict replay without contemporaneous availability evidence. |
| Paired-site or multi-hour probabilities | All three rejected | Only a separate coherent member dataset with identity across sites/time, completeness and calibration evidence changes this conclusion. |

For #1, summaries are a labelled descriptive baseline; a null value causes abstention for that requested statistic/window, never an assumed clear sky. For #15, keep ensemble reading separate. Neither matching means nor matching medians establish joint outcomes or a shared trajectory. Late corrections create a new snapshot and cannot affect the old decision. Historical backfills are research reconstructions when receipt is unavailable.

## Offline acceptance

Run from repository root:

```sh
python3 -B docs/experiments/wn3-summary-comparison/proof.py
```

[Fixture](fixture.json) contains three simulated native shapes for the identical request. [Proof](proof.py) compares six keyed site/hour rows per statistic after fraction-to-percent conversion; zero and missing remain distinct. It rejects wrong cell, run, valid time, late/unknown receipt, partial rows, unfinished pagination and a summary assigned a member identity (the two sites deliberately share identical populated values). Missing values agree structurally but do not authorize an observing decision. Output: `PASS: three routes, six keys per statistic, zero/null preserved, eight negative cases`.

No CSV introduced. Relative links and whitespace were checked. Limitations: fixtures do not validate real SDK execution, entitlement, coordinate conventions, units metadata, compressed sizes, delivery, scan costs, archive completeness or forecast skill. The next step requires separate authorization for a bounded access pilot, with each unknown resolved before dependent reads.
