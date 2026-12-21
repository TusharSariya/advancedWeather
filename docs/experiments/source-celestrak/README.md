# CelesTrak interface research

Checked 2026-12-21 for #76, parent #50, handoff to #19. Prefer explicit GP JSON/CSV retrieval and retained original elements with Skyfield for local propagation. [GP contract](gp/README.md), [routes](routes.csv), [fixture](fixture.json) and [proof](proof.py) provide documentation-derived shapes and synthetic checks.

The [provider documentation](https://celestrak.org/NORAD/documentation/gp-data-formats.php) establishes one query service with format choices, current groups and first/last variants. Structured formats preserve longer identifiers. The current service cannot establish historical first receipt. First/last queries are candidate boundary records, with complete archive coverage unverified. Legacy fixed files and TLE retain compatibility limits. XML/KVN parsing remains a gap. No local pass is inferable without propagation, observer location and time.

| Route | Use and limitation |
|---|---|
| GP single object JSON/CSV | Recommended baseline, native contract provided |
| GP GROUP bulk | Same operation and record shapes, additional returned objects and transfer |
| Legacy TLE | Limited identifier range and precision, unsafe fallback for longer IDs |
| First/last element variants | Historical boundary candidates, complete replay unverified |
| Retained local set | Replay only with original receipt and exact numerical elements |

[Skyfield documentation](https://rhodesmill.org/skyfield/earth-satellites.html) demonstrates loading local JSON/CSV through EarthSatellite.from_omm and retaining distinct filenames per query. [Python repository](https://github.com/skyfielders/python-skyfield) documents MIT licensing and ongoing development. Exact installed release and runtime fidelity were not tested. Loader.open can retrieve a URL, whereas from_omm converts a local record. Prefer this maintained client over a new HTTP adapter. Provider documentation and its software links did not establish a dedicated maintained GP retrieval SDK. Generic CSV/JSON readers preserve raw records but cannot propagate. SGP4 support and error reporting need verification in the selected Skyfield release.

Anonymous GP is the baseline public service candidate. No registered, trial or paid GP tier was established. Terms for retention, redistribution and hosting remain unresolved. Documentation warns about two-hour refresh and temporary IP blocks. Enforced quota and reset details remain unknown. Cache results and stop on blocking rather than repeatedly requesting them. A retained fresh compatible set is the fallback, otherwise abstain.

For dry budgeting let B be response bytes and C parsing/propagation CPU, both unmeasured. One daily lookup uses one request, B returned bytes and C compute. Thirty days use 30 requests and 30B transfer. Seven daily versions need 7B storage plus metadata. Provider bytes read internally are unknown. A group request increases B. Client hosting, storage and egress rates, currency and price date remain unknown. Public access does not establish zero total cost. No provider requests or spending occurred.

For #16 preserve NORAD_CAT_ID, EPOCH, exact element values and representation. EPOCH is the orbit reference instant. Issue/publication time is unknown unless separately supplied. First receipt is adapter-generated UTC, absent receipt stays unknown. A content revision is distinct from ELEMENT_SET_NO alone. Site and ensemble member are inapplicable to the element set. Time/location enter a later propagation calculation. No sky brightness, visibility or measured accuracy follows from these records.

The synthetic cutoff is 2027-01-10 00:00 UTC and the later target is 02:00 UTC. The proof uses a conservative invented one-day maximum age for selection, requiring later scientific validation. Equivalent JSON/CSV values deduplicate, truncated identifiers and stale epochs are rejected, a 00:10 receipt is excluded, missing receipt and unavailable primary without cache abstain. Both encodings are synthetic, with no real satellite coverage claim.

Run python3 -B docs/experiments/source-celestrak/proof.py. Expected and observed checks pass. Validate gp with scripts/source_contracts/validate.py in the documented shared environment. Live payloads, OMM completeness, propagation, mirror/archive parity, rights and actual quotas remain unverified.

The [availability extension](availability.md) recommends keeping structured GP for geometry, using retained receipt-backed elements as fallback and rejecting TLE for long identifiers. [Route dispositions](dispositions.csv) separate current geometry from historical boundary context. Two-hour service refresh does not establish a forward accuracy horizon.

## Review completion, 2026-12-21

### Client comparison

Documentation was rechecked on 2026-12-21 without fetching element data. The following versions are documentary evidence, with runtime parity still untested.

| Client and language | Maintainer, maintenance and licence evidence | Route coverage and named operation | Authentication and costs |
|---|---|---|---|
| Skyfield, Python | Brandon Rhodes, [PyPI 1.55 released 2026-08-07](https://pypi.org/project/skyfield/), MIT, [repository](https://github.com/skyfielders/python-skyfield) | [Loader.open and EarthSatellite.from_omm](https://rhodesmill.org/skyfield/earth-satellites.html) support the single and GROUP JSON/CSV workflow. First/last URLs need explicit selection. Local OMM conversion handles retained sets. TLE loading remains limited by representation | Anonymous provider retrieval, no SDK credential or software fee. Network, storage and local compute remain separate costs |
| python-sgp4, Python/C++ | Brandon Rhodes, [PyPI 2.27 released 2026-07-03](https://pypi.org/project/sgp4/), MIT, [repository](https://github.com/brandon-rhodes/python-sgp4) | Local OMM initialization and Satrec.twoline2rv for legacy TLE. Supplies propagation and error codes, with TEME outputs requiring downstream transformations. No GP acquisition or receipt ledger | No authentication or software fee for local execution. CPU cost unknown. Retrieval cost belongs to another client |
| Python csv/json, Python | CPython/PSF, [csv documentation](https://docs.python.org/3/library/csv.html), bundled standard-library maintenance, [PSF licence](https://docs.python.org/3/license.html). Exact local interpreter version must be captured in an implementation | csv.DictReader and json.load decode single, GROUP, first/last and cached structured responses. Existing [recipe](gp/recipes.py) retains fields through conversion. No propagation or TLE parser | Local reads require no provider credentials or network. Software fee zero, local compute/storage unpriced |
| Dedicated provider or generated GP SDK | [Provider format guide](https://celestrak.org/NORAD/documentation/gp-data-formats.php) and [software directory](https://celestrak.org/software/) checked for retrieval SDK/schema links. Neither establishes an official maintained GP client or provider OpenAPI definition | Negative result limited to those discovery pages and the named community clients above. Our local OpenAPI is a research subset. Generating a client from it would not establish service fidelity. XML/KVN client coverage remains unverified | No package, licence, release or authentication contract established. Costs unknown, no SDK recommended on this evidence |

Prefer Skyfield with retained JSON/CSV for eventual geometry work. For this research the standard-library recipe is sufficient. The trace is explicit query URL → complete raw response and receipt event → json.load or csv.DictReader → validated full identifier, epoch and numerical fields → EarthSatellite.from_omm with an externally supplied timescale. Preserve the original row and metadata alongside the converted object. A downloader must distinguish non-200, incomplete bytes and parse errors before constructing a receipt. Local decoding errors must abstain. The proof exercises synthetic parse and selection failures, while HTTP status fidelity and Skyfield runtime errors remain untested. A generated client offers no verified advantage for this small GET interface.

### Comparable dry costs

All quantities below are estimates expressed as formulas, checked 2026-12-21. Each row is an alternative workload, one lookup daily over 30 days, retaining seven daily versions. B is the complete response size for that row, M its receipt/provenance bytes, C its local processing cost. Values are unmeasured. Two sites can share the same elements. Provider internal bytes read are unknown for every remote route. Client bytes read equal returned B before parsing, independent of selected object count.

| Route | Requests per lookup / 30 days | Returned bytes per lookup / 30 days | Seven-version retained bytes | Compute and access terms |
|---|---|---|---|---|
| single-json-csv | 1 / 30 | B_single / 30 B_single | 7(B_single + M) | C_single per lookup, 30 C_single total. Anonymous public GP, no paid tier or billing account established |
| group-json-csv | 1 / 30 | B_group / 30 B_group | 7(B_group + M) | C_group scales with objects and propagation samples. Filtering locally does not reduce returned bytes. Same anonymous service |
| legacy-tle | 1 / 30 | B_tle / 30 B_tle | 7(B_tle + M) | C_tle plus parser validation. Same anonymous terms, unusable for the six-digit fixture regardless of budget |
| first-last | 2 / 60 for both boundaries | B_first + B_last / 30(B_first + B_last) | 7(B_first + B_last + 2M) | C_first + C_last per lookup. A single boundary halves request count. Same anonymous terms, no complete history entitlement established |
| local-cache | 0 / 0 network | 0 / 0 network, B_cache local read each lookup | Existing B_cache + M if unchanged, up to 7(B_cache + M) if seven versions already exist | C_cache per read, 30 C_cache total. Provider quota, authentication, network egress and billing are inapplicable to synthetic local files |

For remote rows, the published usage restrictions in [availability.md](availability.md) apply across requests, with no verified numeric billing quota or priced overage tier. Blocking requires stopping. Thirty daily lookups do not grant an entitlement or justify retries. Provider monetary charges, consumer network egress, CPU rates and storage rates have no verified tariff or currency here. The price-check date is 2026-12-21, with amounts explicitly unknown. If chosen infrastructure charges r_e per byte, r_c per compute unit and r_s per byte-day, calculate transfer × r_e + compute × r_c + retained byte-days × r_s, excluding unknown taxes. Steady-state storage for the single route is at most 30 × 7(B_single + M) byte-days over 30 days, with lower startup occupancy. No cloud resources are required by this local study. Retention and redistribution permission still need confirmation before real capture.

### Complete snapshot-contract disposition

This maps the logical [#16 schema](../16-snapshot-time/README.md). It records gaps and does not assert a complete ingestible snapshot. Element solutions need an agreed kind and validity policy before entering the strict forecast selector, whose issue and revision requirements exceed this synthetic selection proof.

| Contract field | Native evidence or adapter disposition |
|---|---|
| schema_version, policy_version | Adapter-generated positive schema version and immutable selection-policy ID, absent from GP. Current research age limit is synthetic |
| snapshot_id | Adapter-generated immutable identity for normalized elements and provenance. Equivalent encodings may link, while original payload identities remain distinct |
| kind | Orbital solution fitted from observations. Neither existing enum value precisely describes the raw set. Unresolved contract gap, no silent forecast/observation coercion |
| provider, product, product_version | CelesTrak / GP / explicit format and documented interface edition. Payload may omit a product revision, retain unknown |
| grid | No spatial raster. Grid ID, footprint and vertical datum inapplicable to raw elements. Preserve TEME frame and Earth centre as documented defaults, observer height applies only to later propagation |
| run | No forecast run identifier or initialization time supplied. EPOCH cannot substitute for a run or issue time |
| member | No ensemble. Adapter may mark deterministic only with the element-solution semantics recorded |
| variable, units | Preserve each named OMM element and its native units from the GP contract. Version the mapping. BSTAR and derivative normalization still require verification before propagation |
| valid | EPOCH is a reference instant in UTC, not a guaranteed valid interval. Propagated sample UTC and scientifically justified age bounds require a separate derived record |
| issued, published | Unknown unless separately evidenced. EPOCH and HTTP modification times do not establish either |
| received | First successful complete receipt generated by the adapter. Missing receipt stays missing/unknown and excludes operational replay |
| revision | ELEMENT_SET_NO alone provides no reliable revision ordering. Preserve numerical content changes and unresolved order, never invent a revision rank from retrieval order |
| content_id, checksum | Adapter identifies exact retained bytes and computes checksum with algorithm and representation. No native digest established. Synthetic fixtures do not prove authentic provider bytes |
| flags | Adapter records malformed/truncated ID, stale epoch, incomplete payload, unknown release, clock conflict and propagation errors. Native classification is retained separately |
| rights | Source terms reference, checked date, allowed use and redistribution state. Current public access leaves retention/redistribution unknown |
| retention | Explicit unknown permitted deadline for real elements. Local synthetic fixture retention is a project choice. Metadata rule must be defined separately |
| receipt_event | Append immutable event ID, recorded UTC and snapshot reference, preserving first receipt across repeated downloads. Not supplied by GP |
| decision | Adapter stores ID, cutoff, requested objects/slots, policy version, selected IDs, exclusions, evidence mode, manifest ID and software revision. Later propagation also records observer coordinates and target instants |
| TimeEvidence detail | Keep original EPOCH text, UTC convention evidence, absent offset/zone state and conversion version. Receipt carries actual clock evidence. Unknown issue/publication remain tagged unknown. No guessed source release timestamps |

Review verification reran the offline proof with equivalent encodings, ID/age rejection, late and missing receipt, fallback and route integrity cases. CSV structure, relative links and whitespace checks passed. No live propagation, service quota test or measured forecast accuracy is claimed.
