# GHCNh availability review

**Keep GHCNh for historical observation evaluation. Prune it from future forecasting.** Checked 2026-12-21 UTC for #58 and #17. Neither GHCNh nor ISD predicts the 2027-01-10 02:00 UTC observing window. Neither supplies forecast vintages, initialization cycles, ensemble members or event predictions. Station inventories provide context, not evidence of conditions at a nearby observing site.

## Coverage and timing

The [NCEI GHCNh page](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly), with no page publication date stated, describes hourly/synoptic observations and the successor to ISD with additional contributing sources. Its linked news teaser is dated 2026-08-04, not a release timestamp for every file. PSV and Parquet represent the same observation product, not independent verification. Cloud, visibility, wind and temperature availability can differ by station and input source. Precipitation accumulations have their own periods and cannot be treated as instantaneous visibility.

The [v1.1.0 specification](https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh_DOCUMENTATION.pdf), updated 2026-03-10 and previously verified in the [native contract](ghcnh-files/README.md), establishes format rather than delivery readiness. The current documentation-folder link resolves to a JavaScript object explorer in this browser check. This extension did not re-download the PDF. GHCNh earliest and latest populated station/field timestamps, refresh cadence, delivery latency, revision retention and complete local coverage remain unverified. No finite archive retention guarantee was established. Hourly naming is not a promise of an observation every hour.

The [ISD product page](https://www.ncei.noaa.gov/products/land-based-station/integrated-surface-database), publication date unstated, documents 1901 to present, daily updates for active stations, and gaps within station records. This is a dataset-wide range, not confirmed St. John's or Whitbourne coverage. Its v1 release was in 2001 and v2 in 2003. Later QC and source additions can change historical records. The [native format](https://www.ncei.noaa.gov/pub/data/noaa/isd-format-document.pdf) is dated 2018-01-12. Neither these dates nor daily update cadence establish first complete receipt. Current NCEI notices warn of migration-related archival and access delays. Actual latest delivery was not measured.

## Route decisions and backfill

The eight [dispositions](dispositions.csv) join exactly to the unchanged [route inventory](routes.csv). Recommendations concern the stated purpose, not blanket judgments about NOAA services.

| Route | Decision and purpose | Backfill and limits | Reconsideration |
|---|---|---|---|
| bulk-psv | Historical only for station observation labels | Documented `/oa/global-historical-climatology-network/hourly/access/by-year/{year}/psv/GHCNh_{station}_{year}.psv` on www.ncei.noaa.gov. Use verified GHCN station identifiers, UTC observation date and source metadata. Python csv reads local PSV. | Verify station lineage, nulls, quality policy and terms before ingestion. |
| bulk-parquet | Historical only for the same labels | NCEI bulk year/location access offers Parquet. Exact object pattern and column parity remain unverified here. pyarrow is a decoder, not product retrieval support. | Demonstrate a volume advantage and metadata parity before choosing it over PSV. |
| search-order | Deferred for station discovery | Product search/map and certified PDFs are human discovery/order routes. No as-issued archive or automated backfill contract established. | Require a discovery need and order terms, cost and latency. |
| isd-full | Fallback for historical labels | Follow NCEI's ISD bulk link. Legacy candidate `pub/data/noaa/{year}/{USAF}-{WBAN}-{year}.gz` requires endpoint verification. Preserve station identifiers with leading zeros and raw fixed-width records. | Use only after matching station, exact time, report and quality across releases. |
| access-data | Deferred for hourly subsets | [Data Service v1](https://www.ncei.noaa.gov/support/access-data-service-api-user-documentation), publication date unstated, supports dataset/station/time selection. Product key, attributes and GHCNh parity remain unverified. No executable backfill promised. | Require documented product registration and native quality/identity parity. |
| cdo | Deferred for hourly subsets | [CDO v2](https://www.ncei.noaa.gov/cdo-web/webservices/v2), publication date unstated, uses a token and paginated JSON. A discovery link does not establish v2 product coverage. | Verify dataset ID, fields and pagination completeness. |
| isd-lite-summary | Rejected for hourly visibility/quality substitution | Lite omits complicated flags and subhourly records. Daily summaries aggregate times. Neither repairs missing native hourly evidence. | Reconsider only for a separately scoped daily climatology purpose. |
| local | Keep for synthetic replay gates | Retained synthetic examples exercise policy, not live access. Real retained editions would require immutable manifests and receipt evidence. | Revisit after an authorized capture and a complete observation-specific time contract. |

Anonymous bulk access is the no-charge baseline, with unknown local storage/compute costs. Certified orders have unresolved prices. CDO documents 5 requests/second and 10,000/day per token, not a guarantee of product entitlement. API reset timing and bulk quotas remain unknown. No paid fallback is authorized. See [cost formulas and SDK review](research.md) for bounds, client maintenance concerns and unresolved redistribution rights. This review installed nothing and requested no provider payloads.

## What replay can establish

Backfilled observations can label past conditions after station and QC checks. Revised records are retrospective evidence, not exact historical knowledge. An archive download today cannot recover what this system had received at an earlier departure. Forecast-vintage retrieval is inapplicable to every route here. Source issue and publication timestamps absent from native records remain unknown, not observation time or file modification time.

Record exact product/format version, station and station-history edition, coordinates and mapping evidence, report type, UTC observation validity and accumulation period, original units, quality/measurement/source flags, raw artifact identity, retrieval route, first complete receipt and subsequent receipt/revision events. Preserve both references for verified duplicate observations. Never fabricate provider revision ordering from filenames. Forecast run and member are inapplicable. The existing #16 issue-time gap still prevents claiming a complete operational replay contract.

For the synthetic decision at 2027-01-10 00:00 UTC, local time is January 9 at 20:30 in America/St_Johns. The 02:00 UTC target is January 9 at 22:30. The [proof](proof.py) expands the existing normalized [fixture](fixture.json) into illustrative St. John's and Whitbourne aliases without asserting station coverage.

| Synthetic evidence | Expected result |
|---|---|
| Both sites' 23:00 observations received at 23:50 | Eligible historical context under the example's two-hour freshness gate, never a 02:00 forecast. |
| Missing receipt or receipt at 00:10 | Exclude from midnight context. |
| Correction to visibility received at 00:10 | Earlier snapshot unchanged. A later cutoff may select the correction by explicit synthetic revision order. |
| Yesterday's record, wrong site, unverified move or suspect flag | Withhold the paired context. |
| Observation at the future target time | Exclude as midnight context even if a malformed fixture claims early receipt. |

The two-hour gate and revision numbers are test assumptions, not NOAA policies. The native GHCNh reader retains source-specific quality metadata. The normalized fixture's numeric allow-list is not a native GHCNh QC adapter.

Handoff to #17 is a historical-label baseline with full ISD as a conditional fallback, plus explicit exclusions for future advice and strict replay without receipts. Adoption changes only with station/field coverage, quality, rights and capture evidence. Offline checks cover recommendation integrity, original native parsing and synthetic paired cutoff behavior. No field outcomes, forecast skill, live transport, archive completeness or actual receipt latency were measured.
