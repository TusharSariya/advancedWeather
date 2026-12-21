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
