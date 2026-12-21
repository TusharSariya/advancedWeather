# WeatherNext 3 access comparison

Start with the [provider request handbook](API.md): route matrix, quickstart, [service specifications](index.md), [SDK recipes](recipes.py), [native arrays](arrays.md) and [service examples](index.md). The initial research below is retained; time-contract mapping is background only.

Research for #51, parent #50; checked 2026-12-21 UTC. Documentation findings and synthetic results only; no provider calls, installation, spending or measured forecast skill. Consumers: #14 (read budget), #15 (member-preserving access). [Routes](routes.csv), [fixture](fixture.json), [proof](proof.py).

## Route choice and evidence

Recommend canonical ensemble Zarr for joint trajectories, subject to an approved measured read budget and entitlement. Abstain now for live use. Earth Engine (EE), BigQuery (BQ) and statistics Zarr can supply a descriptive baseline but cannot recover member identity or joint space/time dependence. No documented no-charge route preserves full members: ensemble storage is Requester Pays. For an eligible noncommercial user, registered EE is the simplest candidate no-charge summary baseline; eligibility and quota must first be confirmed. Historical archives permit retrospective model comparisons, but operational replay requires our own historical receipt manifests.

The [access guide](https://developers.google.com/weathernext/guides/access-forecast), checked 2026-12-21, lists GCS, EE and BQ, with one allowlist request across surfaces. No dedicated public point API or self-hosted WeatherNext 3 inference distribution is established by that guide; point extraction through clients is supported. No paid contract is required to request access, which does not establish billing exemption. Historical access without allowlisting remains unverified. [Model documentation](https://developers.google.com/weathernext/guides/models) describes global 64-member output from 2024, with hourly initialization from 2026; 0.05-degree station fields are temperature/dew point, not finer clouds. Prior generations are not assumed interchangeable.

| Route | Exact identifier / sample shape | Role and failure handling |
|---|---|---|
| Canonical ensemble range reads | `gs://weathernext_3_0_0_ensembles/zarr/predictions.zarr`, group `res_0p1`; init_time × lead_time × sample × lat × lon | Original member output; gate readiness and horizon, reject NaN or incomplete requested slots |
| Spatial ensemble whole-store copy | `gs://weathernext3_spatial/weathernext_3_0_0/zarr/`; select an explicitly documented per-init path before execution | Alternate layout, not independent evidence; global chunks make point reads expensive |
| Canonical statistics | `gs://weathernext_3_0_0_statistics/zarr/predictions.zarr`; no sample axis | Summary; Requester Pays off does not imply anonymous entitlement |
| Spatial statistics | `gs://weathernext3_statistics_spatial/weathernext_3_0_0_statistics/zarr/` | Summary mirror; count once |
| EE collection and export | `projects/gcp-public-data-weathernext/assets/weathernext_3_0_0_0p1deg`; image per lead, statistic bands | Summary mirror; preserve properties during export; masked cells remain missing |
| BQ SQL | `PROJECT.DATASET.weathernext_3_0_0_0p1deg`, linked via Analytics Hub; geographic row with repeated forecast records | Summary mirror; partition filter and geography restriction; NULL remains unknown |

Identifiers and layouts: [GCS guide](https://developers.google.com/weathernext/guides/gcs); [EE guide](https://developers.google.com/weathernext/guides/earth-engine); [BQ guide](https://developers.google.com/weathernext/guides/bigquery), all checked 2026-12-21. The corresponding `0p05deg` EE/BQ product is not suitable for cloud fraction. Exact spatial object names, compressed sizes, native numeric dtypes and effective account limits remain unverified without metadata reads. A failed auth, quota, timeout or missing-object response never becomes a zero cloud value. BQ row pagination, EE task completion and storage chunk completion must all finish before recording successful receipt.

[Dissemination](https://developers.google.com/weathernext/guides/dissemination), checked 2026-12-21: synoptic GCS target is initialization +7h45; EE/BQ +8h10. Interim targets are +7h10 and +7h25 respectively. These are estimates, not receipt evidence. Synoptic horizons reach 360 hours; interim 48 hours. Do not select the synthetic 23:00 run as a claim of actual availability at midnight. Canonical historical coverage differs from spatial/EE/BQ for 2024–2025 interim runs. Readiness is per group; a preallocated array is not proof of published data.

## Dry budget: two points, three hourly leads, one cloud variable

Assume one lookup daily, 30 days, retain only selected results for seven days. Four-byte numeric values are an explicit sizing assumption, not a verified on-wire dtype. Member output is 2×3×64×4 = 1536 bytes per lookup; summary mean is 24 bytes. Metadata/encoding adds unknown bytes. Retained numeric maxima: 10,752 and 168 bytes. Both sites may share chunks, so do not blindly double reads.

| Route | One lookup requests/read/compute | 30 days and seven-day retention | USD cost basis checked 2026-12-21 |
|---|---|---|---|
| GCS range | M metadata + C chunk/index requests; B compressed bytes; local decode | 30(M+C), 30B; keep 7 results, not whole grids | operations + egress + optional compute + retained storage; B, C and regional rates unresolved |
| Whole-store | List pages + N object reads, S bytes for chosen store; local decode | 30S transfer, up to 7S if retaining full stores | bulk upper scenario relative to selecting same store; S is unknown, no finite authorized dollar ceiling |
| GCS summaries | Same formula with summary chunks; 24 bytes returned | 30Bsummary; 168 numeric bytes retained | Requester Pays off; client compute/storage still possible |
| EE interactive | One combined request or three lead reductions; E EECU time, response R | 30–90 requests, 30E, 7R retention | eligible noncommercial allowance or commercial plan; E unknown |
| EE export | One task plus P status polls, output objects N | 30 tasks +30P polls; destination storage/egress | EE compute plus export destination charges; no free export assumption |
| BQ | One query + polling/result pages; Q billed scan bytes, six rows intended | 30Q; 7R retained | monthly allowance then regional on-demand rate × excess TiB; LIMIT does not bound Q |

[GCS pricing](https://cloud.google.com/storage/pricing) includes operations, retrieval, storage and network; full ensemble requester billing needs a billing project. Historical spatial Nearline retrieval may add cost. [BQ pricing](https://cloud.google.com/bigquery/pricing) documents first 1 TiB monthly query processing free, scoped to account pricing; other account usage consumes it. Overage is `max(0,30Q + other_usage - allowance) × regional_price`; no query was dry-run remotely. Trial credits are excluded. Exact regional prices, storage allowances, entitlement compatibility with sandbox, and egress destination are unresolved, so total USD is unknown, not zero. Raw size is not a compressed transfer bound. Before #14 permits access, obtain shard/codec metadata, bound retries and bytes, use BQ maximum bytes billed, and stop before any unknown budget is consumed.

[EE access](https://developers.google.com/earth-engine/guides/access) requires a registered project. [Quotas](https://developers.google.com/earth-engine/guides/usage) list defaults of 40 concurrent requests and 100 requests/s per project and account, average two concurrent batch tasks; daily compute quota and plan eligibility require account verification. Never evade a quota by switching accounts. GCS/BQ effective rate limits and reset periods beyond the documented BQ monthly allowance remain a prerequisite gap.

[Licensing](https://developers.google.com/weathernext/guides/disclaimers), checked 2026-12-21, distinguishes valid times less than one hour old/future (experimental terms) from older times (CC BY 4.0). Historical attribution and changed-output notice are required; real-time retention/redistribution must be reviewed against the linked terms before adoption. This report distributes only synthetic data. A registered free tier, paid tier and anonymous public documentation access are distinct; no anonymous forecast tier is verified.

## SDK matrix and request trace

Checked 2026-12-21. Library licences do not license forecast data. Current repositories and provider examples are maintenance evidence; no version compatibility was executed or dependency installed.

| Route / client | Maintainer, licence, evidence | Auth, coverage and limits |
|---|---|---|
| EE Python `earthengine-api`, JavaScript EE | Google, Apache-2.0; [repository](https://github.com/google/earthengine-api), [provider recipes](https://developers.google.com/weathernext/guides/earth-engine) | OAuth/service account + project; collection filtering, reduction, batch export; service charges/quotas apply |
| BQ Python `google-cloud-bigquery` | Google, Apache-2.0; [old repository relocation notice](https://github.com/googleapis/python-bigquery), [current package](https://github.com/googleapis/google-cloud-python/tree/main/packages/google-cloud-bigquery) | ADC/project; Client.query with QueryJobConfig, result iterator; service costs apply |
| GCS Python obstore + zarr + xarray | Development Seed [obstore](https://github.com/developmentseed/obstore) MIT/Apache-2.0; [Zarr](https://github.com/zarr-developers/zarr-python) MIT; [Xarray](https://github.com/pydata/xarray) Apache-2.0 | Provider GCS example directly documents this stack; authenticated GCSStore and requester project for ensembles. ObjectStore retrieves; xarray labels/decodes; neither creates receipt evidence |
| Whole-store GCS Python storage SDK | Google [package](https://github.com/googleapis/google-cloud-python/tree/main/packages/google-cloud-storage), Apache-2.0 licence verification pending because repository fetch failed | Candidate list_blobs/download_to_filename; ADC and billing. Generic retrieval only, not product-aware decoding; do not adopt before layout and client verification |

Prefer the provider's xarray/Zarr/obstore example for members. No hand-written HTTP is justified. EE's own client suffices for summaries; geemap adds convenience but no lost members. Searched provider access, GCS, EE and BQ guides for a dedicated WeatherNext SDK/point endpoint: none documented there; this is not a universal absence claim. Self-hosted inference and generated product-specific clients remain unsupported by inspected evidence.

Documented pseudocode only, never executed remotely:

```text
GCS: GCSStore(bucket, prefix, requester billing configuration)
 -> zarr.storage.ObjectStore(read_only=True)
 -> xr.open_zarr(group='res_0p1', consolidated=True, decode_timedelta=True)
 -> select explicit init, check is_processed/max_lead_hours
 -> select lead offsets and sample=7, vectorized sites with longitude % 360
 -> compute -> validate all cells -> retain original coordinates/attrs and receipt event
EE: ee.ImageCollection(ID).filter(start_time == run)
 -> filter forecast_hour -> select cloud statistic band -> reduce at two points
 -> retain start_time/end_time/ingestion_time_utc alongside values
 -> for export: ee.batch.Export.table.toCloudStorage; await success and complete receipt
BQ: Client.query(parameterized SQL, QueryJobConfig with maximum_bytes_billed)
 -> result() pages -> retain init_time, geography, forecast.time, forecast.hours, statistic
SQL shape: SELECT init_time, geography, f.time, f.hours, f.<cloud_mean>
 FROM PROJECT.DATASET.weathernext_3_0_0_0p1deg CROSS JOIN UNNEST(forecast) f
 WHERE init_time=@run AND f.hours IN UNNEST(@leads) AND <bounded geography predicate>
```

Band names, unit attributes and schema must be verified before execution; placeholders deliberately prevent treating this as an adapter. On auth failure stop; on quota/timeout use only a previously complete eligible cache or abstain, with bounded retry policy to be specified separately.

## Mapping to #16 and handoff

[Time contract](../16-snapshot-time/README.md) and [availability decision](../../decisions/0001-forecast-availability.md) apply. Proposed normalized mapping:

| #16 fields | Native mapping / explicit gap |
|---|---|
| provider/product/version, kind | Google / WeatherNext / 3.0.0; forecast, never observation or static context |
| grid, site | GCS lat/lon EPSG:4326; preserve selected cell and requested illustrative coordinates separately; vertical datum unknown for surface cloud |
| run | GCS/BQ init_time; EE start_time; retain native UTC text and lead offset |
| member | GCS sample identifier string; summary has statistic identity and member not applicable, never deterministic or member 7 |
| variable/units | cloud fraction dimensionless; retain native variable spelling and unit attribute; absent attributes missing, semantics unknown until verified |
| valid | init+lead with cross-check to BQ forecast.time / EE end_time; hourly instant for cloud |
| issued | provider issue time unknown; initialization is not asserted to be issue time |
| published | EE ingestion_time_utc is surface availability candidate; numeric epoch unit needs verification; GCS sentinel existence alone not exact release time; BQ missing |
| received/receipt_event | adapter-generated first complete successful receipt in UTC, append-only; unavailable historical receipt unknown |
| revision | provider revision ordering unknown; never infer from fetch time |
| flags | adapter records partial, missing, stale, quota and timing conflicts; native quality codes not established |
| snapshot_id/content_id/checksum | adapter-generated immutable identifiers and payload representation; unavailable checksum explicit, no authenticity claim |
| rights/retention | dated terms, valid-time licence boundary; live redistribution/retention unknown pending review |
| schema_version/policy_version/decision | adapter-generated policy, manifest, cutoff, exact slots, selected versions and exclusions |

Missing means an expected field was absent; unknown means evidence cannot establish its value. Neither becomes a fabricated timestamp. Archived availability and revisions are the main #16 gaps. The synthetic proof uses explicitly fictional issued/revision evidence to exercise selection, not to claim the real feed supplies it.

Fallback summary output changes the question: descriptive mean at two places is possible, member-7 trajectory is not. #14 should bound canonical range reads against a chosen store before approval; #15 should validate client versions, native schema, completeness and revision evidence. Reconsider recommendations if a documented member-preserving free endpoint, measured shard budget, or historical receipt evidence appears.

## Reproduction

From repository root: `python3 -B docs/experiments/source-wn3/proof.py`. Expected/actual: PASS, member identity at both sites and all three leads, rejected summary substitution and partial run, duplicate summary counted once, late revision excluded at 00:00 and eligible at 00:10, unknown receipt excluded, missing publication preserved, quota/unavailable fallback abstains. Fixture specifies the hypothetical Jan 10 2027 decision and Jan 9 20:30 America/St_Johns display. No coverage on that night is asserted. CSV structure, local links and `git diff --check` are checked before publication.
