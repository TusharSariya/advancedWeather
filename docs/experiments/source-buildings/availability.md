# Buildings availability review

Keep Overture for candidate obstruction context. It supplies static editions, not forecasts, nowcasts or dated observations of an observing night. No future horizon, hourly valid step, initialization cycle or predictive delivery lag applies. Monthly editions can inform future planning only with explicit uncertainty about intervening construction and missing heights. Checked 2026-12-21 using public documentation only.

## Editions and backfill

The [release calendar](https://docs.overturemaps.org/release-calendar/) lists 2023-07-26-alpha.0 as its earliest edition and 2026-12-16.0 with schema v2.1.0 as current. Monthly releases began in October 2023. Its displayed update date is 2026-11-09. These are documented editions, not verified populated dates at either site. The same page specifies a maximum 60-day public retention period, approximately two releases. Old release notes survive, as do changelogs and bridge files where provided. They cannot reconstruct deleted full building records. This supersedes the unresolved retention statement in the earlier [research ledger](research.md).

The next proposed release is 2027-01-20.0. Calendar dates can change. Publication hour, complete-file delivery latency and mirror lag bounds are unknown. The date suffix identifies hotfixes, not receipt order. Minor schema changes can occur monthly and major changes quarterly. The old route inventory's schema v2.0.0 remains a historical contract, not a claim that it describes the latest edition. Validate the actual schema before accepting new files.

For authorized backfill within retention, resolve an explicit edition and both `theme=buildings/type=building` and `type=building_part` partitions under `s3://overturemaps-us-west-2/release/<RELEASE>/` or the corresponding Azure release directory. The [catalog documentation](https://docs.overturemaps.org/getting-data/cloud-sources/), updated 2026-10-27, gives those paths. Its general archive language does not override the release calendar's deletion policy. Availability of each requested object and site remains unverified. Older backfill requires an independently retained, lawfully usable extract. A newly obtained historical edition is retrospective context unless original receipt evidence survives.

## Route decisions

All eight original route and access keys are preserved in [dispositions.csv](dispositions.csv).

| Route | Decision and useful purpose | Temporal and coverage limit |
|---|---|---|
| official-files | Keep for pinned obstruction context | GeoParquet source of record, monthly editions and hotfixes, limited public retention |
| python-bbox | Keep for bounded exploration | Official `overturemaps` client reads the same files. Latest discovery is mutable, record resolved edition and stop full-scan fallback |
| duckdb | Fallback for explicit edition SQL | Same data, no independent evidence. Use retained native columns and pinned paths, not mutable latest views |
| catalog | Keep for edition discovery | Metadata cannot establish site completeness or original receipt. Save resolved manifest |
| explorer | Rejected for complete automated obstruction evidence | Inspection tiles have unstable fields and no production availability commitment. Reconsider only a separately documented complete stable export contract |
| mirrors-free | Deferred for alternate obstruction access | Community editions can lag. Require field parity, retained editions and verified allowance before use |
| mirrors-paid | Deferred for alternate obstruction access | Same uncertainty plus entitlement and approved bounded spending |
| local-cache | Fallback for exact retained context | Original receipt, completeness and site identity required. Retention does not certify present physical accuracy |

The [Python guide](https://docs.overturemaps.org/getting-data/overturemaps-py/), updated 2026-03-11, documents bbox retrieval and GeoJSON, GeoJSONSeq and GeoParquet output. The [mirror guide](https://docs.overturemaps.org/getting-data/data-mirrors/), updated 2026-05-06, describes monthly copies with possible delay. Neither supplies a delivery SLA. See [native recipes](native/README.md) and [cost and SDK evidence](research.md) for the client methods and unknown byte budgets. Anonymous source access is not zero resource cost. Registered partner allowances and paid tiers remain unverified. [Buildings attribution](https://docs.overturemaps.org/attribution/#buildings) requires licence and source review before retaining or redistributing an extract. The page was checked on the audit date, its publication date was not established.

Footprints, parts and heights share edition cadence, not necessarily acquisition dates. [Building schema](https://docs.overturemaps.org/schema/reference/buildings/building/), updated 2026-09-17 and displayed as v2.0.0, defines optional metre heights and floor counts. Floors cannot become metres. Parent-part joins must preserve edition and identity. Missing parts, provenance or height prevent a clear-horizon conclusion. Release date and source update time are not physical validity guarantees.

## Decision evidence and handoff

For the synthetic 2027-01-10 00:00 UTC decision, target 02:00 UTC, the existing fixture supplies an 8 m St. John's feature received at 23:50. Its 12 m revision arrives at 00:10 and cannot change the earlier decision. The extension creates an explicitly synthetic Whitbourne counterpart to test separate site and feature identity. This is not surveyed coverage at either place. Missing receipt, incomplete input, wrong identity and context explicitly judged unsuitable all produce abstention. No numerical staleness threshold is invented because the physical epoch is unknown. The [offline proof](proof.py) exercises these cases and route-table mutations, including reversed row order.

For #21 and #16, retain edition and patch, schema, feature ID/version, part-parent links, file identity and checksum, exact query bounds, CRS, native units, property-level sources, measurement evidence and complete receipt per site. Keep publication, physical epoch and source-update time separately nullable. Preserve all revisions and the decision manifest. Forecast run, member and valid step are inapplicable. Reject context judged stale by separately established site evidence without converting it into an empty obstruction map.

Prune production Explorer use and postpone mirrors. Reconsider after authorized site completeness checks, field surveys, schema compatibility and measured bounded costs. Keep official bounded exploration and retained exact context as the handoff candidates. No provider payload, live client, field accuracy or forecast skill was tested. Forward coverage remains static context only, with the next edition proposed for 20 January 2027 rather than a prediction for 10 January.
