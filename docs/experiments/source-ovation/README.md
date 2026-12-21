# OVATION access comparison

Checked 2026-12-21 UTC for #77, parent #50 and consumer #28. Public documentation and synthetic examples only. Prefer a bounded evaluation of swpc-kit for numerical retrieval, preserving native data and receipt evidence. SDK integration and live coverage remain untested.

## Routes and meaning

The [NOAA product page](https://www.spaceweather.gov/products/aurora-30-minute-forecast) describes a 30–90 minute horizon depending on solar-wind travel, with northern and southern displays. The rendered map is the simplest anonymous viewing baseline. It cannot supply a calibrated probability for a particular observer, weather, equipment or travel window.

The inventory identifies the numerical endpoint at `https://services.swpc.noaa.gov/json/ovation_aurora_latest.json`. Expected envelope has Observation Time, Forecast Time, Data Format and coordinates of longitude, latitude and intensity. Verify these names and semantics against a permitted future sample before ingestion. Coordinate normalization must preserve original longitude and grid ordering. This research makes no request to that endpoint. Map pixels and numerical grid are related outputs from one model.

| Route | Shape and use | Limits |
|---|---|---|
| Latest numerical JSON | One global grid, no pagination established | Overwrites latest, publication and revision evidence uncertain |
| Rendered maps | North/south images with legend and time | Display only, no numerical fallback |
| Historical records | Retained permitted snapshots | No complete official issue-time archive verified |
| Local fixture | Synthetic normalized JSON | Offline policy evidence only |

The [2020 NOAA upgrade notice](https://www.weather.gov/media/notification/pdf2/scn20-98ovation_2020.pdf) documents version 2.0. This does not establish current payload version. Native dtype, cadence guarantee, grid dimensions, update latency and error payloads remain unverified. Missing timestamps, partial rows and nonfinite values require rejection. Preserve fallback mode as unknown if the payload lacks it. A forecast target is an instant, not guaranteed validity throughout the preceding hour.

## SDK choices

The [swpc-kit repository](https://github.com/Tabrigos/swpc-kit), checked 2026-12-21, identifies a Python community client maintained by Tabrigos under MIT. It labels itself beta, mentions first PyPI release 0.3.0, and exposes tests and a changelog. Python 3.12+ and optional client dependencies apply. It documents `Client.ovation_aurora()` and `parse_ovation_aurora`. Conditional requests and age/error checks are described. Its API and metadata fidelity require integration testing before adoption. Retain receipt and raw headers outside its parsed object.

[OvationPyme](https://github.com/lkilcommons/OvationPyme) implements the model in Python. It does not establish parity with the operational service or provide an interchangeable forecast archive. Exact release, licence and current maintenance were not verified, so self-hosted inference is deferred. Provider product documentation disclosed no official retrieval SDK. The bounded search checked NOAA documentation and the two repositories. No generated client contract was verified. Images need a browser, and Python json is sufficient for local fixtures.

Future documented trace, not executed, is Client with the client extra, then ovation_aurora, then validation of target/source times and complete grid. Handle RateLimited by stopping until a later run, preserve compatible cached data only while its target remains usable, and abstain on stale or unknown modes. Prefer this client over raw HTTP if its metadata survives. A local parse example would pass saved bytes to parse_ovation_aurora and compare native timestamps and every coordinate with the decoded model. No package installation occurred.

## Dry workload and rights

One global JSON lookup costs one request, B transferred bytes and O(number of grid rows) parsing work. Thirty daily lookups cost 30 requests and 30B transfer, with at most 7B payload retention before metadata overhead. Two site queries can share the same grid. B is unknown without a permitted sample. Map use adds one image request per selected hemisphere, using its own unknown size M. Historical files use one local read each, with no new provider transfer. Self-hosted inference adds unknown solar-wind retrieval and compute.

No documented paid tier, free credit, registration requirement or billing account was established for the anonymous public product. No dollar charge is claimed merely because it is public. Provider quotas, commercial reuse, retention rights and redistribution conditions remain unverified. Client MIT terms do not establish payload rights. Budget estimates are formulas checked 2026-12-21, with host USD rates unknown and no spend. Stop on rate limits, missing terms or unknown billable operations. A daily workload is a cost comparison, not adequate operational refresh for this horizon.

## Mapping and proof

Map Observation Time to source-input time, Forecast Time to valid instant and complete retrieval to adapter-generated received time. Provider, product, grid, units, original coordinate convention and content identity accompany the record. Publication, issue and revision ordering remain unknown unless independently evidenced. No ensemble member is assumed. The current forecast-only #16 schema needs an explicit source-observation time and mode contract. Do not infer publication from the HTTP date.

[fixture.json](fixture.json) uses invented normalized timestamps and points. [proof.py](proof.py) tests a 60-minute forecast, 30-minute setup with 30 minutes remaining, 130-minute setup with expiration, unknown timestamps, late corrections, longitude wrap and unavailable or over-quota fallback. It rejects rendered output. Run `python3 -B docs/experiments/source-ovation/proof.py` from root. Expected and actual result is PASS. Tests use normalized data and do not validate a provider parser.

#28 should confirm actual native metadata, SDK behavior, mode semantics and rights before adoption. Historical replay requires retained receipts, and unavailable evidence must remain visible.

## Native service contract

The [SWPC service folder](swpc/README.md) provides OpenAPI 3.1.0, method/status-bound examples and opt-in SDK recipes. It covers numerical file access. Map, archive and local routes retain their documented limitations. Synthetic examples do not verify native grid completeness, error bodies or SDK behavior.

## Availability extension

Keep OVATION for near-term context and abstain for a two-hour forecast. The [availability review](availability.md) separates five-minute cadence, variable forecast lead and remaining time at setup. [Route dispositions](dispositions.csv) and [offline checks](availability_check.py) cover all existing routes without claiming live validation.

## Review completion, 2026-12-21

The following tables complete the earlier comparison without changing its audit dates. Only documentation was retrieved. Numerical data, maps and remote SDK execution remain untested.

| Client and language | Maintainer, licence and maintenance evidence | Authentication and cost | Route coverage and decision |
|---|---|---|---|
| swpc-kit, Python | Tabrigos, MIT. [Repository and changelog](https://github.com/Tabrigos/swpc-kit) reviewed today describe beta status, first PyPI version 0.3.0 and tests. Latest stable release date remains unverified | Anonymous public SWPC route, no key documented. No package fee established, local compute and network charges depend on host | `Client.ovation_aurora()` retrieves numerical data. Parser handles saved content. Conditional candidate pending metadata parity |
| OvationPyme, Python | lkilcommons. [Repository](https://github.com/lkilcommons/OvationPyme) identifies LGPL-3.0 and 92 commits. Last release and active support remain unknown | Local model execution requires no service authentication. Upstream solar-wind acquisition has separate unknown terms. Compute and input costs unknown | Model implementation only. Defer operational substitution until version, inputs and parity verified |
| Python `json`, Python | Python Software Foundation. [Maintained standard-library documentation](https://docs.python.org/3/library/json.html) and [licence](https://docs.python.org/3/license.html), checked today. Version follows installed interpreter | No authentication or network for local files. No separate decoder fee, local CPU/storage apply | Retained snapshots and synthetic fixtures. `read_saved` in [recipes.py](swpc/recipes.py) preserves native envelope and coordinate triples, raises on missing keys or malformed row shape |
| Browser, implementation chosen by operator | Browser version, maintainer and licence depend on selection and are unverified here | Anonymous map viewing, browser and network costs depend on host | Rendered context only, no numerical decoding contract |
| Official or generated retrieval SDK | No supported SDK located in the NOAA product documentation or its Data section. No provider OpenAPI generator contract established | Authentication and pricing unavailable for an unidentified client | Bounded negative result. Local OpenAPI file is our research profile and cannot establish provider endorsement |

The bounded search examined the linked NOAA page, swpc-kit and OvationPyme repositories and Python documentation on this date. It establishes candidate coverage and unresolved maintenance questions, without proving the absence of other clients. The earlier OvationPyme licence uncertainty is resolved as LGPL-3.0. Its maintenance and operational parity remain unresolved. Decoder licence terms do not establish data redistribution rights.

The tested local trace is saved synthetic JSON → `read_saved(path)` → required-envelope and triple-shape checks → unchanged source time, target time and coordinates. Missing envelope data raises `ValueError`, malformed JSON raises the JSON decoder error, and default `fetch()` raises before network access. Complete grid coverage, finite-value validation, native time interpretation and typed SDK equivalence need further validation before ingestion. The future remote method trace above remains pseudocode.

| Route | One lookup and 30-day workload | Read versus returned bytes | Compute, egress and seven-day retention | Billing and overage assumptions |
|---|---|---|---|---|
| Latest JSON | 1 GET, 30 GETs. Two sites share a grid | Provider backend reads unknown. Wire B, parsed representation P unknown. Transfer 30B plus headers | O(grid rows) parse each call, measured CPU time unknown. Network egress 30B at unknown rate. Payload storage at most 7B plus receipt metadata | Anonymous, no trial or paid tier established. Numeric quota/reset and billing-account requirement unknown. Stop on 429 rather than paid upgrade |
| Rendered map | 1 image GET per hemisphere, 30 per hemisphere. Page discovery adds unknown requests | Provider reads unknown. Image M, monthly 30M, both hemispheres 60M | Image decode CPU unknown. Transfer charged by host at unknown rate. At most 7M per hemisphere retained if permitted | Same anonymous uncertainty. Browser ancillary requests excluded from image baseline and must be budgeted separately. No guaranteed allowance |
| Retained snapshot | 1 local file read, 30 local reads | B bytes read each time, chosen-point result S unknown. No provider transfer | O(grid rows) parsing. Zero provider egress. Up to 7B for seven distinct retained versions, metadata extra. Initial acquisition charged to JSON route | Local network quotas inapplicable. Storage/CPU tariffs depend on host. Original retention rights remain required |
| Local fixture | 1 local file read, 30 reads | F bytes per read, 30F local I/O. No provider reads or transferred data | Local CPU, at most F for one immutable fixture or 7F if daily versions. Zero network egress | Synthetic specification is fixture.json. Authentication, billing account, service quota, resets and network overages inapplicable |
| Self-hosted model candidate | U input requests and I input bytes per run, 30U and 30I monthly, all unknown | Upstream backend bytes unknown. Model output O bytes unknown | 30T CPU-seconds at unknown T, input egress 30I, up to 7(I+O) retained plus model assets | No run performed. Input service tariffs and quotas unknown. Defer until separately budgeted |

All rates and price dates are unknown as of this review. For a hypothetical USD host, monthly monetary cost is requests × request rate + transferred GB × egress rate + CPU-hours × compute rate + average stored GB × monthly storage rate. Seven-day peak storage is a capacity bound, not a monthly storage charge. No numeric USD total or zero-cost promise follows from the unknown rates. A daily refresh supports cost comparison only. Operational refresh would require its own cadence and budget.

| #16 field | Source or adapter disposition and remaining gap |
|---|---|
| `schema_version`, `policy_version` | Adapter-generated immutable identifiers. Current fixtures are partial records, no full adapter version assigned |
| `snapshot_id` | Adapter-generated immutable record ID after content and metadata capture |
| `kind` | Forecast for numerical OVATION. Observation Time describes input provenance and does not turn the forecast into an observation |
| `provider`, `product`, `product_version` | NOAA SWPC and OVATION evidenced by product docs. Actual payload model version unknown, historical upgrade notice insufficient |
| `grid` | Native longitude/latitude triples retained. Identifier, full footprint, CRS, height convention and vertical datum unknown or require explicit not-applicable justification |
| `run` | Provider identifier and initialization unavailable. Observation Time cannot substitute for model initialization |
| `member` | No member identity established. Deterministic designation requires adapter evidence, no invented ensemble |
| `variable`, `units` | Native intensity preserved with Data Format. Versioned variable semantics and units require confirmation. No visual probability conversion |
| `valid` | Forecast Time is candidate UTC instant, preserve original string and verify scale. No manufactured interval |
| `issued`, `published` | Unavailable in documented envelope. Retain unknown states, never copy observation time or HTTP date |
| `received` | Adapter-generated first successful complete receipt with evidence, original format, UTC scale and conversion version. Unknown receipt excludes historical operational replay |
| `revision` | Provider order unavailable, preserve unknown. Content change alone does not establish revision chronology |
| `content_id`, `checksum` | Adapter-generated exact-byte identity and digest with algorithm/representation. Unavailable until permitted bytes retained |
| `flags` | Generated partial/corrupt/time-conflict/publication-unavailable states plus native mode if provided. Unknown mode remains explicit |
| `rights`, `retention` | Source terms reference, retrieval date, permitted uses, redistribution and retention rules remain unresolved. Client licence cannot fill these fields |
| `receipt_event` | Generated immutable event ID, receipt UTC and snapshot reference. Repeat fetches append events without overwriting first receipt |
| `decision` | Generated ID, cutoff, slots, policy, selected IDs, exclusions, evidence mode, manifest ID and software revision. Freeze manifest before replay |

All TimeEvidence entries need original text, time scale, offset/zone when applicable, conversion method/version and evidence reference. Missing source fields and unknown semantics remain distinct. These gaps prevent claiming a complete #16 ingestion record. The synthetic proof establishes policy behavior with known invented inputs only.
