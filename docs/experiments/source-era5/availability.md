# ERA5 availability review

Checked 2026-12-21 for #68. **Retain CDS for historical context only.** Prune ERA5 from upcoming-window forecast selection. Reanalysis assimilates information unavailable at the original decision and is neither a direct sky observation nor an archived operational forecast. Its internal forecast steps do not change that conclusion. This review used public documentation and synthetic tests only.

## Route decisions

| Route | Recommendation and backfill | Coverage and delivery limits |
|---|---|---|
| CDS point | Historical only. Use `cdsapi.Client.retrieve` with `reanalysis-era5-single-levels-timeseries`, dates, variable and point selected through the product form. CSV or NetCDF. | [Catalogue](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels-timeseries) published 2025-03-17, updated 2026-12-21. Hourly, 1940 to present, nearest grid point. Exact latest populated hour and cloud-field selection remain unverified. |
| CDS grid | Historical only. Use the same client with `reanalysis-era5-single-levels`, product type, variable, dates, times and area. GRIB is the listed native delivery format. | [Catalogue](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels) published 2018-06-14, updated 2026-12-21. Hourly analysis from 1940 to present. Daily ERA5T about five days behind, final two to three months later. This is expected latency, not receipt evidence. |
| NCAR mirror | Deferred. Candidate bulk historical backfill via `s3://nsf-ncar-era5/` in us-west-2, with CF NetCDF4 readers after authorized retrieval. | [Registry](https://registry.opendata.aws/nsf-ncar-era5/) gives monthly updates with three to four month lag and anonymous access. Citation dates the dataset to 2019, but page publication and archive endpoints are unspecified. Verify object layout, cloud fields, revisions and cost before selection. |
| Legacy mirror | Rejected for maintained ongoing backfill. Prune in favor of CDS. | [Registry](https://registry.opendata.aws/ecmwf-era5/) explicitly says maintenance stopped and points to NCAR. Its old description says coverage since 2008 with planned extensions. Neither those plans nor the former monthly cadence establish current completeness. Page publication, last populated date and deletion policy are unknown. |

The NCAR registry describes analyses and internal twelve-hour forecasts initialized at 06 and 18 UTC. These are retrospective model products, not forecasts delivered ahead of those hours. The CDS uncertainty product has ten members at three-hourly intervals and a coarser grid than the deterministic atmosphere. Means and spreads cannot replace members. Monthly averages cannot represent the 02:00 target. Point extraction and ERA Explorer are views of the same underlying data, not independent evidence. Explorer remains an inspection aid rather than an additional machine route.

Cloud fraction is a historical covariate. Precipitation and radiation require their own accumulation/step interpretation, rather than borrowing instantaneous cloud validity. Reanalysis has no useful future horizon or nowcast for this task. Native-model forecast step, analysis cycle, valid hour and release edition must remain distinct. Exact field parity across point, grid and mirrors has not been measured.

## What can actually be replayed?

Backfill retrieves historical estimates, potentially revised. It does not retrieve our original receipt history. Neither catalogue establishes indefinite retention of all provisional editions, absence of gaps, or recovery of an overwritten ERA5T version. The 1940 start is documented temporal coverage, not a claim that forecasts were published in 1940. Changing observing systems and revisions also limit comparisons across decades. Latest complete hour, individual revision history and gap counts require a separately permitted audit.

Preserve product and variable identifiers, units, grid, requested and selected coordinates, analysis cycle and step where supplied, member or statistic, valid UTC, ERA5T/final edition, provider release when known, actual first complete receipt, payload identity, request/job provenance and revision relationships. Missing publication or receipt stays unknown. Store each received edition separately. Do not substitute file modification time or the daily schedule for receipt.

CDS requires registration, a token and dataset terms acceptance through its [documented client setup](https://cds.climate.copernicus.eu/how-to-api). The catalogue lists CC-BY. NCAR links its own data terms and advertises no-account access, which does not price downstream compute, storage or transfer. No provider request, cloud operation or installation was made. Retain the [existing cost and SDK assessment](README.md) and resolve quotas, rights and budgets before acquisition. Generic S3 clients do not validate product coverage.

## Synthetic departure example

At 2027-01-10 00:00 UTC, target 02:00 UTC, St. John’s and Whitbourne require the same window. The added [offline check](availability_check.py) uses invented cloud fraction 0.4 at both sites for 2027-01-01 02:00 UTC, received January 9 at 23:50. This can be historical context. It is stale and inappropriate as a forecast for January 10, even with timely receipt. A revision received at 00:10 and a version with missing receipt cannot alter midnight context. A wrong-site record cannot fill the other site's slot. A later reanalysis of the target hour can be evaluated retrospectively but cannot enter the departure forecast.

The original [fixture](fixture.json) deliberately has unrealistic release timing for boundary tests. It is not evidence of ERA5 delivery on that night. All examples are synthetic, with no observed calibration or skill claim.

Hand off two historical-only routes, one deferred mirror and one rejected maintained-backfill route to #23, #35 and #50 through [dispositions](dispositions.csv). Reconsider point/grid preference after verified cloud-field parity and bounded extraction costs. Reconsider NCAR after dated coverage and revision checks. Reconsider the legacy rejection only if a maintained successor contract is demonstrated. Upcoming-window use would require a different operational forecast product and its own approval, not a relabelled ERA5 archive.
