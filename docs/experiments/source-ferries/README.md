# Ferry source interfaces

Checked 2026-12-21 for #91 and #50. Handoff to #32. Recommend the registered NL511 terminal feed together with reviewed schedule evidence. [Terminal contract](terminals/README.md), [routes](routes.csv), [fixture](fixture.json) and [proof](proof.py) supply the research. All examples are synthetic. Actual crossing availability remains unverified.

[Marine Services](https://www.gov.nl.ca/ti/ferryservices/) directs schedule and status users to NL511. Its pages and linked PDFs contain human timetable information. Effective seasons, departure terminal, local clock and exceptions require review. No stable timetable record schema or queue-time API was established. The [schedule index](https://www.gov.nl.ca/ti/ferryservices/schedules/) is a discovery aid. A status label alone cannot confirm a particular departure. Federal and provincial services require distinct identities.

| Route | Client and coverage | Limitation |
|---|---|---|
| NL511 terminal JSON | Standard Python JSON reader preserves fields | No supported product SDK found in provider API docs or targeted SDK search |
| Schedule pages and PDFs | Manual review and retained edition | No supported extraction SDK established |
| Website, app and telephone | Human confirmation | No replay guarantee or machine response contract |
| Retained local evidence | Python reader and receipt metadata | Requires historical capture and retention permission |

A generic maritime tracking SDK cannot establish NL511 schedule coverage. No maintained generated client was verified. The committed reader uses Python's standard library. Retrieval pseudocode is a bounded HTTP GET with query key and format=json, then status check, JSON decoding and read(value). Transport implementation, runtime compatibility and client pin remain untested. No network recipe runs here.

[Developer documentation](https://prod-nl.ibi511.com/developers/doc) requires registration and a key and states ten calls per sixty seconds. Quota scope, exact reset and overage behavior remain unverified. Public human access is the baseline for manual planning. No verified paid or trial API tier, billing requirement or redistribution licence was established. Confirm terms before retention. Let B be the complete terminal JSON and S the timetable bytes. One lookup takes at least two requests and B+S returned bytes, thirty daily lookups 60 requests and 30(B+S) bytes without caching, seven-day retention 7(B+S). Server read bytes, decode CPU, egress/storage prices, currency and overage cost are unknown. Self-hosted retention adds local compute and disk cost. These are dry formulas, with no spend.

For #16, terminal Id and service identity locate the source record. LastUpdated is provider modification time. Schedule effective dates describe validity after manual interpretation in America/St_Johns. Publication and revision identity may be absent. Actual first receipt is adapter-generated UTC. Member is inapplicable. Preserve original schedule text, zone, edition and raw status separately. Missing receipt is unknown. A later status cannot revise the earlier decision. Retained eligible cancellation evidence may support abstention during an outage. Expired schedules or uncertain status require confirmation. Queue time remains unknown.

Run `python3 -B docs/experiments/source-ferries/proof.py` and the shared validator on `docs/experiments/source-ferries/terminals`. Expected and observed synthetic checks pass cancellation precedence, terminal/season mismatch, unknown queue, late and missing receipt, outage fallback and malformed native records. No live payload, PDF parsing, coverage, SDK interoperability, service latency, archive completeness or rights was tested.

The [availability review](availability.md) recommends two Keep routes for status and planned times, human confirmation as Fallback and retained evidence as Historical only. The [dispositions](dispositions.csv) cover every existing route. No documented forecast horizon or historical status archive was established. The proof also checks recommendation integrity and unchanged decisions after late revisions.
