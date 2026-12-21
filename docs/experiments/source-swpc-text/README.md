# SWPC bulletin access comparison

Checked 2026-12-21 UTC for #79, parent #50, handoff #28. Public documentation and synthetic examples only. SDK execution and provider payloads were not tested.

Use the provider's text bulletin as the baseline, retaining exact bytes and receipt time. A matching archived bulletin received before the decision is a possible fallback. A general outlook cannot establish local aurora visibility.

## Routes and fields

[Three-day product documentation](https://www.swpc.noaa.gov/products/3-day-forecast) links the text delivery and archive. The request specification is an anonymous GET of services.swpc.noaa.gov/text/3-day-forecast.txt. Preserve issue header, dated columns, UT interval labels, forecast Kp and explanatory text. This is a text table with strings, numeric indices and forecast intervals. Exact current header grammar and missing-value markers remain unverified. There is no pagination for one bulletin. A truncated or changed header must fail parsing.

[27-day documentation](https://www.swpc.noaa.gov/products/27-day-outlook-107-cm-radio-flux-and-geomagnetic-indices) describes the longer outlook. [Subscription documentation](https://www.spaceweather.gov/content/subscription-services) identifies weekly issuance with daily radio flux, planetary A and largest planetary K forecasts. Its delivery candidate is text/27-day-outlook.txt on the same host. Keep daily maxima distinct from three-hour Kp. The radio-flux unit and exact native numeric schema require verification. Neither bulletin supplies ensemble members or site coordinates.

[NCEI archive documentation](https://www.ncei.noaa.gov/products/space-weather/partners/swpc-products-and-data) provides dated historical products and currently warns of cloud-migration access delays. It distinguishes the three-day geomagnetic forecast beginning November 2022 from other reports. Product equivalence, gaps and revision retention must be checked before matching an archive to a live bulletin. Directory timestamps and HTML freshness cannot establish issue or receipt time. No complete JSON equivalent or independent mirror was verified. The product documentation specifies three-day issuance at 0030 and 1230 UTC. Delivery latency remains unknown.

## Client assessment

All links checked on the date above. Provider product documentation contains no verified packaged bulletin SDK or OpenAPI specification. Searches for SWPC forecast clients found the following candidates.

| Client | Evidence | Decision |
|---|---|---|
| JimFlannery space_weather_data_mcp, Python | [Repository](https://github.com/JimFlannery/space_weather_data_mcp) documents get_forecast, combining several forecast texts. Exact release, licence and maintenance commitment unverified | Retrieval candidate, but concatenation may lose individual receipt and identity. Do not adopt until preservation and errors are tested |
| st-bender pyspaceweather, Python | [Repository](https://github.com/st-bender/pyspaceweather) documents CelesTrak, GFZ and OMNI index access. Version/licence not established here | No verified SWPC bulletin support. An index client cannot replace these forecasts |
| Python urllib.request and local text reader | [Current Python docs](https://docs.python.org/3/library/urllib.request.html), Python core maintenance, [PSF licence](https://docs.python.org/3/license.html) | Generic retrieval only. Standard library has no package fee, no product parser |
| NCEI archived file | Local Python pathlib reader | Decoder only. Retrieval client and file naming compatibility need validation |

Prefer the community retrieval client if it can retain each original text, timestamp and transport error. Until that is established, generic HTTP with a bounded text read is the simplest conditional route. Pseudocode for future authorized integration is urlopen(documented_url, timeout=10), read a bounded complete response, preserve bytes and headers, validate issue and every table date, then record receipt. On HTTP error, quota, timeout or parse failure use an eligible cached edition or abstain. No library was installed or called remotely.

## Costs and rights

Anonymous product pages establish a public route. No recurring fee, trial credit, billing-account requirement, quota reset, rate ceiling or paid tier was verified. Subscription registration is separate from direct downloads. Self-hosting still incurs runtime and storage costs. Exact retention and redistribution terms require verification before storing provider payloads publicly.

For two bulletins per lookup, let their byte lengths be B3 and B27. One lookup makes two requests and transfers at least B3+B27 bytes plus protocol overhead. Thirty daily lookups make 60 requests and transfer 30(B3+B27). Seven-day retained raw payloads occupy 7(B3+B27), plus metadata. Parsing is linear in bytes. Archive lookup adds listing/index requests of unknown size. Downloading a whole archive is outside this workload. USD total on 2026-12-21 is an unevaluated formula of requests, hosting, egress and storage prices. Unknown provider limits preclude a cost guarantee. Over-quota behavior must stop or use a matching cache. Local synthetic proof has zero network cost.

## Mapping and evidence

Map provider NOAA SWPC, product and bulletin identifier to source identity. Preserve issuance as issued, table periods as valid half-open UTC intervals, and actual successful receipt separately. Publication is unknown unless evidenced. Checksums can identify exact retained bytes but cannot order revisions. Model member, grid and station are inapplicable. Unit, quality and native source text must accompany each value. #16 needs explicit support for outlooks and missing revision order. A later archive download cannot prove that our system possessed it earlier.

Run `python3 -B docs/experiments/source-swpc-text/proof.py`. The invented three-hour interval crosses midnight from 23:00 to 02:00 UTC. It tests date preservation without asserting native bin alignment. The proof rejects a malformed header, a daily outlook used as a local alert, missing receipt and a late correction, and tests cache fallback on unavailable and quota cases. Expected and observed result is PASS. #28 must verify actual bulletin grammar, units, SDK behavior and rights before operational use. [Fixture](fixture.json) and [route matrix](routes.csv) preserve remaining limits.

## Service contract

| Route | Native contract | Coverage |
|---|---|---|
| Three-day and 27-day text | [Bulletin service](bulletins/README.md) | Two GET file operations, text examples and offline recipes |
| NCEI discovery | Product archive links above | Exact edition path and parity unverified, no fabricated operation |

The original replay proof remains the acceptance baseline. Shared OpenAPI validation supplements its semantic checks.

## Availability review

Keep both bulletins for their distinct regional and advance-planning purposes. Use NCEI only for historical edition study. The [availability review](availability.md) distinguishes forward horizons, issuance, unknown delivery lag and historical forecast coverage. The [route dispositions](dispositions.csv) preserve the original route matrix. The extended proof exercises synthetic target containment and receipt cutoffs.

## Review completion, 2026-12-21

The following expands the initial audit. Documentation was rechecked without retrieving bulletins or installing clients. The earlier uncertainty statements remain historical observations.

| Candidate and language | Maintainer, maintenance and licence evidence | Authentication and cost | Route coverage and recommendation |
|---|---|---|---|
| space_weather_data_mcp, Python | JimFlannery [repository](https://github.com/JimFlannery/space_weather_data_mcp) displays MIT licence and two commits. No dated release was exposed in the inspected release section. Ongoing maintenance commitment remains unknown | README describes direct SWPC access. No provider key documented for text retrieval. Local MCP configuration and dependency costs remain deployment-specific. MIT supplies no service allowance | `get_forecast` can retrieve several texts, but per-bulletin receipt and error preservation remain untested. Conditional candidate only |
| spaceweather, Python | Stefan Bender, [registry](https://pypi.org/project/spaceweather/) lists 0.4.2 released 2026-07-01 and GPLv2, with [source](https://github.com/st-bender/pyspaceweather) and documentation links | Local library has no usage fee. Upstream authentication and transfer costs depend on its index sources. No authenticated SWPC bulletin method established | CelesTrak/GFZ/OMNI indices. Exclude as a substitute for SWPC bulletin retrieval |
| urllib.request, Python 3.13 | Python core, maintained versioned [documentation](https://docs.python.org/3.13/library/urllib.request.html), [CPython source](https://github.com/python/cpython/tree/3.13/Lib/urllib), PSF licence linked above | Anonymous requests for documented text routes. No library fee. Network, execution and storage costs remain separate | `urlopen` handles transport with timeout and status/error inspection. No native bulletin parser. Simplest conditional acquisition path |
| pathlib, Python 3.13 | Python core, [documentation](https://docs.python.org/3.13/library/pathlib.html), [source](https://github.com/python/cpython/tree/3.13/Lib/pathlib), PSF licence | Local filesystem permissions, no service account or network fee | `Path.read_bytes()` preserves retained bulletin bytes for either live-route cache or NCEI edition. It does not acquire archives or establish prior receipt |

The bounded search inspected the SWPC three-day and 27-day product references, NCEI archive guidance, both candidate repositories and the spaceweather registry. No supported provider SDK or published OpenAPI generator input was established there. This is a negative result for these sources, not an exhaustive package census. The local OpenAPI contract describes the proposed download subset and does not establish provider endorsement. The [local recipe](bulletins/recipes.py) and [contract explanation](bulletins/README.md) trace documented file operations and synthetic readback. Generic transport errors and malformed dates must retain separate failure reasons. Community client equivalence requires an additional preservation test before adoption.

### Comparable dry budget

All monetary inputs are unknown USD rates assessed 2026-12-21. B3, B27 and A denote complete returned payload bytes. L is archive discovery bytes and q its request count. R denotes provider bytes scanned, which response length cannot establish. Metadata size M and measured CPU duration t must be added. No paid, registered-free or trial tier was verified for these routes. They cannot be assigned invented allowances.

| Route/tier | One lookup requests and read/returned bytes | Thirty daily lookups | Seven-day retained raw bytes | Compute, billing and overage disposition |
|---|---|---|---|---|
| Three-day anonymous text | 1, provider R unknown, returned B3 | 30 requests, 30B3 returned | 7B3 | O(B3) parsing, t unmeasured. Provider fee, quota/reset and overage tariff unknown. Stop on quota/error |
| 27-day anonymous text | 1, provider R unknown, returned B27 | 30 requests, 30B27 returned even when weekly edition repeats | 7B27 upper bound without deduplication | O(B27), t unknown. Same unverified provider limits, no local-alert fallback |
| NCEI public archive candidate | q+1, provider R unknown, returned L+A | 30(q+1), 30(L+A) without index cache | 7A plus retained index metadata | O(A) read/parse and discovery work. Edition availability, rate limits and charges unknown. Abstain when no equivalent dated edition exists |
| Retained synthetic local fixture | 0 service requests, local read F bytes, network terms inapplicable | 30F local read bytes | F once, or 7F for distinct daily fixtures | Local CPU only, no provider billing, quota or overage. Attribution is [fixture specification](fixture.json) |

Thirty-day infrastructure cost is `requests × request_rate + transferred_GB × egress_rate + CPU_seconds × compute_rate + average_retained_GB × monthly_storage_rate`. Use observed transfer including protocol overhead for billing, and document whose egress is charged. Seven-day rolling payload retention is distinct from 30 days of downloads. No numerical rates, server-side scans or cache savings were measured. Metadata retention and rights must be resolved before collecting real payloads.

### Complete snapshot dispositions

This table covers every field in the [#16 logical schema](../16-snapshot-time/README.md). It specifies future adapter responsibilities, not a completed ingestion record.

| Contract field | Native evidence or required disposition |
|---|---|
| schema_version, policy_version | Adapter-generated immutable schema and cutoff-policy identifiers |
| snapshot_id | Adapter-generated unique immutable ID for normalized edition and metadata |
| kind | Forecast for both outlooks. Daily/three-hour semantics require explicit variable identity |
| provider, product, product_version | NOAA SWPC and named bulletin. Preserve edition header, unknown formal product version |
| grid | Regional/global context with explicit unknown footprint details. Spatial grid, vertical datum and observer height inapplicable to bulletin indices |
| run | Initialization and model run unknown. Bulletin issuance cannot establish initialization |
| member | Deterministic product designation requires explicit adapter convention. No ensemble identity supplied |
| variable, units | Native Kp/A identifiers and validated index units. Radio-flux native unit remains unverified, do not guess |
| valid | Parsed dated UTC interval for Kp or daily period for outlook, preserve original text and scale. Reject ambiguous dates |
| issued, published, received | Issue header TimeEvidence. Publication unknown. Receipt generated only after complete successful acquisition, original receipt immutable |
| revision | Provider ordering unknown unless explicit correction evidence establishes it. Hash ordering is invalid |
| content_id, checksum | Adapter-generated content identity and digest over exact retained byte representation, subject to rights |
| flags | Adapter-generated malformed header, truncated, unknown publication, missing units, clock conflict and unresolved revision flags |
| rights | Evidence reference, checked date, permitted uses and redistribution status. Current exact payload rights remain unknown |
| retention | Payload deadline and metadata rule remain unknown until rights resolved. Seven-day workload assumption is not a licence grant |
| receipt_event | Adapter-generated immutable event ID, receipt UTC and snapshot reference. Append subsequent downloads |
| decision | Adapter-generated ID, cutoff, requested slots, policy version, selected IDs, exclusions, evidence mode, manifest ID and software revision |

Every TimeEvidence record must retain original text, scale, supplied offset, applicable zone, conversion method/version and evidence reference. Missing fields remain missing, uncertain interpretation remains unknown. Historical archive discovery cannot reconstruct a lost decision manifest or original receipt event.
