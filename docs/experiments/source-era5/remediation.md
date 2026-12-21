# Cost and snapshot mapping follow-up

Checked 2026-12-21 UTC for #68. This supplements the original audit. The estimates below are arithmetic assumptions for two public illustrative sites, three hours, one four-byte variable, one lookup daily for 30 days, and seven daily extracts retained. They do not establish product field availability or authorize retrieval.

## Comparable dry budget

Let G be selected grid cells, B the complete encoded bytes returned per lookup, R remote bytes read, P status polls per job, D download requests, L discovery requests, and T local processing hours per lookup. All are unknown until a bounded retrieval is authorized. Numeric payload excludes file headers, metadata and compression. USD is the comparison currency, with no priced service quote established on 2026-12-21. GB below means decimal 10^9 bytes.

| Route | Requests per lookup / 30 days | Numeric payload per lookup / 30 days | Actual read and returned bytes | Seven-extract retention | Compute and transfer |
|---|---|---|---|---|---|
| CDS point | Two jobs + 2P polls + D downloads / 60 + 60P + 30D | 24 B / 720 B | R unknown, returned B unknown | 168 numeric bytes, actual 7B | Queue CPU unknown, local 30T hours, network 30B |
| CDS grid | One job + P polls + D / 30 + 30P + 30D | 12G B / 360G B | R unknown, returned B unknown | 84G numeric bytes, actual 7B | Queue CPU unknown, local 30T hours, network 30B |
| NCAR mirror candidate | L listings + D object/range GETs / 30(L+D) | Desired 24 B / 720 B, physical granularity unknown | R and B unknown, whole files may greatly exceed desired values | 7B if retaining fetched extracts, object cache budget separate | Subset decode 30T hours, network 30B, no server subset assumed |
| Deprecated mirror | No planned requests / zero | No planned payload | Not applicable to selected workflow | No new retention | Excluded, no new compute or transfer |
| ERA Explorer inspection | Unknown interactive requests / unknown | No validated numeric export | Browser traffic unknown | No reproducible payload retention established | Browser runtime unknown, excluded from automated comparison |
| Local synthetic fixture | Zero / zero network requests | Six synthetic values would be 24 B / 720 B under the same assumption | Remote read zero, network return zero, local fixture file size separate | Seven copies would be 7 × local file bytes, no need to duplicate immutable fixtures | Local 30T hours, zero egress |

Monthly local cost is `(30T × compute USD/hour) + (7B / 10^9 × storage USD/GB-month)`, using steady-state retention as a conservative storage ceiling. Add `30B / 10^9 × transfer USD/GB` and request charges where applicable. Rates, local runtime and encoded sizes remain unknown. No total price can therefore be claimed. For the fixture, remote request and transfer charges are inapplicable. Local machine costs remain outside this zero-cloud-spend experiment.

| Route | Access, quota and billing disposition on review date | Limit or overage trigger |
|---|---|---|
| CDS point/grid | Registration, token and manual dataset terms acceptance documented by [CDS setup](https://cds.climate.copernicus.eu/how-to-api). No per-call price, billing requirement, paid tier or trial credit verified there. Numeric quota scope and reset unknown | Queue/quota rejection requires cached compatible context or abstention. Stop before any billable route or unbounded transfer |
| NCAR | [Registry](https://registry.opendata.aws/nsf-ncar-era5/) documents unsigned access without an AWS account. It does not quote local compute, storage or downstream transfer tariffs. No paid/trial tier or quota/reset established | Object size, read count and consumer infrastructure prices must be bounded before retrieval. Account-free access alone cannot price a complete workflow |
| Deprecated mirror | No maintained retrieval recommendation | Route remains rejected |
| Explorer | Inspection only, no verified numeric export, API quota or paid tier | Abstain from automated acquisition |
| Synthetic fixture | [fixture.json](fixture.json) defines invented local inputs. Accounts, provider quotas, resets, billing, credits and service overage are inapplicable | No network fallback |

The NCAR registry describes monthly updates lagging realtime by three to four months and points to UCAR terms. This supports historical context only. The [CDS point listing](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels-timeseries) describes nearest-grid-point output and CSV/NetCDF. Neither catalogue establishes our historical receipt. No bucket listing, payload, pricing API or account operation was performed.

## Complete disposition against issue 16

This maps every field in the [logical contract](../16-snapshot-time/README.md). It is an adapter design and gap inventory. The small synthetic proof omits most descriptive fields and cannot validate a full ingestion record.

| Contract field | Mapping and explicit gap |
|---|---|
| schema_version, policy_version | Adapter-generated immutable version identifiers. Absent in current fixture. Adoption must pin approved schema and context-selection policy |
| snapshot_id | Adapter-generated immutable ID per edition, bytes and normalization. Fixture id is synthetic only |
| kind | Reanalysis/context role has no direct value in #16's forecast/observation enum. Requires an explicit contract decision. Never silently label ERA5 as an operational forecast or direct observation |
| provider, product, product_version | ECMWF/C3S plus exact CDS dataset or NCAR curation and edition. Provisional/final flag retained. Exact payload version unverified |
| grid | Preserve native CRS, selected cells, footprint and height convention plus requested sites. Missing datum/height values remain explicit unknown. Catalogue resolution alone does not establish payload grid identity |
| run | Analysis initialization when evidenced, otherwise unknown. Valid hour or dataset publication cannot replace initialization. Fixture lacks provider run evidence |
| member | Deterministic only for the selected deterministic analysis. EDA member identities require separate native metadata and are unverified here |
| variable, units | Cloud fraction 0.4, dimensionless 1 in synthetic example. Native name, packing, fill and quality metadata await permitted decode |
| valid | Native hour converted to UTC instant or evidenced interval. Preserve original text and time scale. Never infer receipt from validity |
| issued, published, received | Independent TimeEvidence objects. Current source issue/publication semantics unknown. First successful complete receipt is adapter-generated. Absent expected native fields use missing, uncertain meanings use unknown. Fixture strings are simplified test vectors |
| revision | Provider-evidenced order required. ERA5T/final labels are not sufficient numeric revision history. Unknown/incomparable editions remain unresolved for version selection |
| content_id | Adapter identifier for exact retained bytes or permitted representation. No real content identifier captured here |
| checksum | Future adapter records algorithm, digest and byte representation. Real payload checksum unavailable because no payload retained. Fixture identity cannot establish provider authenticity |
| flags | Preserve quality, missingness, partial/corrupt, unknown publication and clock conflicts. Real native flag mapping unverified |
| rights | Dataset/curation licence reference, retrieval date, use and redistribution disposition. CDS listing references CC-BY, NCAR links UCAR terms. Exact payload permission needs review |
| retention | Seven days is this cost scenario, not a licence entitlement. Permitted deadline and metadata retention rule unknown pending terms review. Synthetic authored fixture has no provider-imposed network retention rule |
| receipt_event | Adapter-generated immutable event ID, recorded UTC, snapshot reference and complete-transfer evidence. Append refetch events while preserving first receipt. Current fixture has no receipt-event envelope |
| decision | Adapter-generated decision ID, cutoff UTC, exact requested slots, policy version, selected IDs, exclusions, evidence mode, immutable manifest ID and software revision. Existing proof demonstrates cutoff behavior but does not persist this complete manifest |

A historical context result must remain outside operational forecast selection even when its valid time matches. Missing receipt, unresolved edition order, unsupported kind, incomplete payload or unknown rights blocks adoption under the corresponding contract requirement. #23 and #35 receive an explicit context-only recommendation with these gaps retained.

The API setup page currently calls the advanced datastores package Incubating, while the earlier repository review reported Graduated. Treat that documentation discrepancy as unresolved and pin a released client before future integration.
