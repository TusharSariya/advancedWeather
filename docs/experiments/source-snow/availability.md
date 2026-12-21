# Snow availability review

Keep MOD10C1 as dated snow context for #27, not as a prediction of the observing window. Checked 2026-12-21 using public documentation only. The [route recommendations](dispositions.csv) preserve all four [existing routes](routes.csv). No granule, account or remote SDK execution was used.

| Route and collection | Recommendation and useful coverage | Remaining limits and reconsideration |
|---|---|---|
| CMR discovery, 007, anonymous | Keep for finding original observation granules by acquisition day and version | Catalog metadata cannot establish snow or receipt. Reconsider if links or version filtering fail. |
| NSIDC distribution, 007, registered | Keep for dated snow context with native quality fields | Require authenticated retrieval and HDF-EOS5 verification before operational adoption. |
| Hosted subset, 007, unknown access | Deferred | No confirmed service-product pairing. Revisit with a documented subset retaining QA, grid identity and granule provenance. |
| Legacy collection, 061, registered | Historical only for explicitly versioned retrospective comparisons | HDF-EOS2 and different calibration prevent silent substitution. Revisit current use only with documented ongoing coverage and a validated separate decoder. |

## Forward and historical coverage

Neither collection predicts snow. Forecast horizon, forecast valid steps, initialization cycles and ensemble members are inapplicable. Daily acquisition aggregation is the time resolution, not a guaranteed daily arrival hour. Scheduled production time, delivery lag, revision cadence and actual receipt latency remain unknown for all routes. A hosted subset would inherit the source acquisition dates and add processing delay, not create future information.

The [NSIDC 007 catalog](https://nsidc.org/data/mod10c1/versions/7), checked 2026-12-21, lists daily global 0.05 degree observations from 2000-02-24 to present in HDF-EOS5. “Present” supplies no latest complete granule timestamp. The [061 catalog](https://nsidc.org/data/mod10c1/versions/61), checked the same day, gives 2000-02-24 through 2026-12-01 and HDF-EOS2. Neither catalog displays a publication date. These ranges describe past observations, never historical forecast vintages. They do not establish completeness at either Newfoundland site, retention guarantees or retention of every superseded revision.

The [007 guide](https://nsidc.org/sites/default/files/documents/user-guide/mod10c1-v07-userguide.pdf) was published in November 2026, with file specifications dated 2026-07-17. It documents darkness and mission outages as coverage limits. Collection 7 changes calibration inputs and file format while retaining the snow algorithm. A reprocessed old acquisition is not evidence that collection 007 was available on that old day. Snow, cloud-obscured fraction, clear index and QA describe the same daily observational product. Cloud or poor QA cannot be interpreted as zero snow. Gap-filled values cannot be promoted to current measurements.

## Backfill and prospective capture

Use the [CMR recipe and pagination contract](cmr/README.md) with `short_name=MOD10C1`, `version=007` and the desired acquisition interval. For legacy work explicitly request `061`. Follow returned original download links after Earthdata authentication, retaining granule ID and revision. Do not construct filenames or infer download availability from a search hit. The [CMR API documentation](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html), checked 2026-12-21 with publication date unspecified, documents temporal/version searches and Search-After pagination. Search and retrieval may backfill observations but cannot reconstruct original receipt evidence.

Prefer Python earthaccess `search_data`, then `login` and `download` as described in the [existing SDK assessment](README.md). Use a format-appropriate local reader for the original arrays. Binary parsing and redirects remain untested. No verified hosted subset endpoint or SDK establishes equivalent coverage. The simplest candidate remains registered NASA distribution with anonymous metadata discovery. The existing dry costs remain applicable. User compute, storage, transfer, quotas and entitlement must be checked before collection. The guide requires a dataset citation including subset and access date. Do not infer unrestricted redistribution from public discovery.

Record collection, granule and revision identity, acquisition interval, processing and production metadata, publication when known, actual first complete receipt, original URL and payload digest, extraction software, grid cell and site alias, native QA and units. Preserve unknown timestamps. Production time and CMR modification time are not receipt time. Preserve each revision separately. Historical backfill with no original receipt is usable for retrospective snow studies only, not strict decision replay.

## Synthetic two-site cutoff

For the 2027-01-10 00:00 UTC decision, or January 9 at 20:30 in America/St_Johns, the target is 02:00 UTC. The [proof](proof.py) extends the [synthetic fixture](fixture.json) to both St. John's and Whitbourne. January 9 snow values of 40 percent with QA 0 and a complete 23:00 receipt give dated context of 0.4 at each site. They do not assert conditions at 02:00 or actual January coverage.

Missing receipt excludes a candidate. A revised 60 percent value received at 00:10 leaves the midnight result unchanged and becomes eligible at 00:10. Wrong collection or site, cloudy cells, stale gap fills and unavailable primary data cannot fill the required pair. The proof requires the same acquisition day at both sites. This is a conservative synthetic comparison policy, not a measured physical freshness threshold.

Hand off this bounded recommendation to #27 and #50. Prune MOD10C1 from the forecast-input role while retaining its observation-context purpose. A verified delivery trace, complete native parsing and site coverage could support operational intake. A documented subset preserving all required fields could change the deferred route. Forecast skill, actual arrival latency and archive completeness remain unmeasured.
