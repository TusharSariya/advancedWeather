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
