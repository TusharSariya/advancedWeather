# DONKI and CME Scoreboard research

Checked 2026-12-21 for #84 and parent #50. Handoff to #28. [Events](events/README.md) and [Scoreboard](scoreboard/README.md) have separate scoped OpenAPI documents. [Routes](routes.csv), [fixture](fixture.json) and [proof](proof.py) describe synthetic evidence. Recommend bounded public DONKI queries with retained raw responses. Scoreboard use remains conditional on resolving its native response envelope.

The [CCMC API directory](https://ccmc.gsfc.nasa.gov/tools/API/) lists independent services. [DONKI guidance](https://ccmc.gsfc.nasa.gov/tools/DONKI/) reports the September 2026 migration and describes research-quality information. Legacy kauai URLs should be reconciled with current documented hosts. The current DONKI-API specification supplies richer nested shapes than the web page. No provider event payload was collected. Documentation-only downloads supplied the contracts. This evidence cannot establish historical completeness or operational reliability.

| Route | Native content | Limit |
|---|---|---|
| CME events | Event IDs, versions, analyses and linked simulations | Multiple estimates share one event |
| Notifications | Message issue time, linked event IDs and text | Issue time differs from first receipt |
| WSA-Enlil | Inputs, completion time and impact lists | Model arrival supplies research context |
| Earth Scoreboard | Community predictions with date and method filters | Upstream GET schema leaves envelope open |
| Legacy and display | Historical links and human interpretation | Migration and parity require validation |
| Retained snapshots | Original response plus receipt and source | Collection and rights must be established |

SDK search covered the provider API directory, API references and Python NASA client documentation. No maintained provider SDK was established. [Nasapy](https://pypi.org/project/nasapy/) by Aaron Schlegel is an MIT Python wrapper, with version 0.2.7 published June 2020. Its [documentation](https://nasapy.readthedocs.io/) covers NASA DONKI access. Compatibility with the migrated CCMC services and current maintenance remain unverified. Prefer evaluating a generated client from the bundled provider schemas, then Requests transport if no suitable client is confirmed. Generated clients cannot repair the Scoreboard envelope gap. Standard-library JSON preserves native structures locally. Actual SDK execution, version pins, retries and fidelity remain untested.

For #16 preserve activityID, versionId and original nested analyses. SubmissionTime is provider submission, messageIssueTime is notification issue, modelCompletionTime is model completion, and arrival time is a prediction target. Actual first receipt is adapter-generated UTC and is unknown when absent. No release time may be inferred from event start. Geographic site and ensemble member are inapplicable to this event query. A model method or multiple analysis entries cannot become independent weather members. Exact temporal and unit semantics still require provider guides and payload validation. No local aurora visibility follows from these fields.

Dry budget for all four selected operations is four requests and B total returned bytes per lookup, 120 requests and 30B bytes per 30 daily lookups, and 7B retained bytes plus metadata. Internal server read bytes, CPU, compression, provider quota/reset, currency, pricing, overage and hosting rates remain unknown. Public access has no verified paid tier or billing requirement here. Confirm reuse, publication acknowledgements and researcher collaboration requirements in provider guidance before collection. No spending occurred.

Run `python3 -B docs/experiments/source-donki/proof.py` and the shared validator on the events and scoreboard folders. Expected and observed synthetic results cover one event with two estimates, unchanged early replay, later revision, missing receipt, unavailable/over-quota fallback and malformed JSON rejection. No measured forecast skill, live fidelity or calibrated percentage is established. Scoreboard field placement, provider null/error behavior, rights and SDK compatibility remain adoption blockers.

The [availability review](availability.md) recommends keeping event, notification and simulation research context, deferring Scoreboard and legacy ingestion, and using receipt-proven retained records as fallback. [Dispositions](dispositions.csv) preserve route identity and [offline checks](availability_check.py) exercise the decision cutoff. No fixed forward horizon or delivery SLA was established.

## Remediation evidence, 2026-12-21

The following comparison supplements the original audit. Rechecked the CCMC API directory, Nasapy API reference and PyPI, Requests documentation, OpenAPI Generator Python documentation and repository, and Python JSON documentation. This bounded documentation search established no provider-maintained DONKI or Earth Scoreboard SDK. It does not establish that none exists. No event query or installation was performed.

| Client and maintainer | Maintenance and licence evidence | Authentication and cost | Route coverage and decision |
|---|---|---|---|
| Nasapy, Python, Aaron Schlegel | [Repository](https://github.com/aschleg/nasapy), [registry](https://pypi.org/project/nasapy/), MIT, 0.2.7 June 2020. API docs identify 0.2.3, so version parity is uncertain | NASA key or restricted demo key documented. No library fee identified. NASA gateway allowances cannot be transferred to CCMC hosts | [API reference](https://nasapy.readthedocs.io/en/latest/api.html) covers DONKI event families. Notifications, simulations and migrated-host parity need method-level testing. Earth Scoreboard support unestablished. Defer |
| OpenAPI Generator, Java tool producing Python, OpenAPITools | [Repository](https://github.com/OpenAPITools/openapi-generator), Apache-2.0, current maintained project. Exact adopted release unselected. [Python generator](https://openapi-generator.tech/docs/generators/python/) marked stable | Derives declared auth from specification. Local generation cost depends on CPU/storage, no library service charge identified | Events, notifications and simulations are candidates from bundled schemas. Scoreboard's open envelope remains unresolved. Generated names, unknown-property fidelity and errors require testing |
| Requests, Python, PSF/community | [Documentation](https://requests.readthedocs.io/en/latest/) displays 2.34.2, [repository and licence](https://github.com/psf/requests), Apache-2.0 | Explicit auth supported. Current public CCMC schemas declare none. Local client fee absent, service/transport costs unresolved | Named GET transport for all current routes. No DONKI interpretation. Simplest candidate where generated validation adds no verified fidelity. Legacy only after host reconciliation |
| json, Python standard library, Python Software Foundation | [Documentation](https://docs.python.org/3/library/json.html), [licence](https://docs.python.org/3/license.html), maintained with CPython | Local decoder, no auth or network charges. Local compute/storage only | All retained JSON, preserving nested objects. Does not retrieve or validate arrival semantics. Used by existing offline recipes |

For a future transport trace use the exact dictionary from `events/recipes.py:request_plan()`, pass its URL and parameters to `requests.get(..., timeout=(5, 20))`, then inspect status before decoding. A timeout, 429 or other non-success ends this attempt and allows only the receipt-proven fallback. Keep response status, headers, raw body, request parameters, complete-receipt UTC and content identity before calling `response.json()`. JSON alone discards HTTP evidence. Preserve unknown fields and original strings. Reject malformed JSON and incomplete reads. These are unexecuted transport instructions, with no claim that retry headers or native errors were verified. The offline `read()` function is exercised against the synthetic nested event and malformed JSON by the proof. A generated client must demonstrate equivalent retention and exception behavior before adoption.

## Comparable dry route budgets

All terms below are planning variables dated 2026-12-21. B is returned body bytes for that route, H is response/header overhead, C is local processing seconds per lookup, and M is retained metadata bytes. One daily lookup uses one bounded date query with no retry or pagination assumed. Provider bytes read internally remain unknown for every remote query. Discovery, split date windows and retries add requests and bytes. Rates, currency, billing eligibility, quota scope/reset and overage triggers have not been established for current CCMC hosts. No verified paid tier or automatic billed overage is identified. Stop on quota failure.

| Route and tier | Requests per lookup / 30 days | Returned bytes per lookup / 30 days | Compute per month | Seven-day retained storage |
|---|---|---|---|---|
| Events, current public | 1 / 30 | B_e / 30 B_e | 30 C_e | 7(B_e + M_e) |
| Notifications, current public | 1 / 30 | B_n / 30 B_n | 30 C_n | 7(B_n + M_n) |
| Simulations, current public | 1 / 30 | B_s / 30 B_s | 30 C_s | 7(B_s + M_s) |
| Scoreboard, current public | 1 / 30, hypothetical until envelope resolved | B_b / 30 B_b | 30 C_b | 7(B_b + M_b) |
| Legacy gateway or display | No scheduled use. If explored, Q_l / 30 Q_l | B_l / 30 B_l, linked pages counted separately | 30 C_l | 7(B_l + M_l) |
| Retained synthetic fixture | 0 / 0 network requests | Network inapplicable. Local read B_f / 30 B_f | 30 C_f | One immutable B_f plus metadata, or seven distinct daily snapshots |

Remote client transfer is approximately B+H per query before compression differences. Provider egress, client network, compute and storage charges require actual tariffs. Monetary cost would be requests times request rate plus transferred bytes times egress rate plus CPU seconds times compute rate plus byte-month storage times storage rate. Each rate and its currency is unknown here, so no dollar total is asserted. The seven-day formula is steady retained volume, not cumulative monthly downloads. For all four current routes together, 120 requests and 30(B_e+B_n+B_s+B_b) body bytes matches the original aggregate. Software licences do not grant data redistribution rights. Real retained-response rights remain unresolved. Synthetic fixture network, authentication, provider quota and overage terms are inapplicable.

## Complete snapshot-contract gap disposition

The [#16 logical schema](../16-snapshot-time/README.md) requires more than the current demonstration supplies.

| Field | Proposed mapping or explicit gap |
|---|---|
| schema_version, policy_version | Adapter-generated immutable versions, absent in native API and fixture |
| snapshot_id | Adapter-generated identity per retained version, absent |
| kind | Arrival predictions can be forecast context. Event observations need separate observation records. Mixed payload cannot receive one guessed kind |
| provider, product, product_version | NASA CCMC, endpoint family and pinned schema/product edition. Exact data edition unknown |
| grid | Earth impact context, no site grid. CRS, datum, footprint and observer height explicitly inapplicable or unknown |
| run | Model identity/completion retained, initialization semantics unverified. Event identity alone cannot substitute for a simulation run |
| member | Model or method identity retained separately. No ensemble member established. Do not silently set deterministic |
| variable, units | Arrival instant and event metadata. Native scalar units and parameter definitions require validation |
| valid | Individual predicted Earth arrival as a tagged instant. Event start and observed arrival remain separate. No local visibility interval supplied |
| issued, published, received | Submission/message issue/model completion have distinct meanings. Actual publication unknown. Complete first receipt adapter-generated, absent means unknown |
| revision | versionId retained, evidenced ordering still required. Scoreboard revision sequence unresolved |
| content_id, checksum | Adapter-generated retained payload identity and digest with byte representation. Absent from current native mapping |
| flags | Adapter-generated missing receipt, unknown publication, partial or malformed body, time conflict and unresolved envelope flags |
| rights | Provider licence/acknowledgement references and retrieval date required. Redistribution remains unknown |
| retention | Seven days is a budget assumption, no provider grant. Actual permitted deadline and metadata policy unresolved |
| receipt_event | Append-only adapter event with UTC and snapshot reference, absent from provider payload and current fixture |
| decision | Adapter-generated cutoff, requested slots, policy, selected IDs, exclusions, evidence mode, manifest and software revision. Current proof supplies only a subset |
| TimeEvidence | Preserve raw text, original scale, offset, zone, conversion version and evidence. Current fixture uses labelled UTC strings, incomplete for full ingestion |

The downstream recommendation remains research context for #28 with local visibility unknown. Neither client selection nor these mappings establish complete operational ingestion.
