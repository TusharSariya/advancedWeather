# Parks Canada access evidence

Checked 2026-12-21 for #92 and #50. Handoff to #32. Recommend manual review of the official viewing, hours and bulletin pages, preserving dated evidence and confirming uncertain facility access with the park. No documented Terra Nova hours or closure API was found. This package therefore defines a local evidence record. It does not claim an HTTP interface or automated scraping contract.

## Routes and native shape

| Route | Document shape and use | Limitation |
|---|---|---|
| [Viewing descriptions](https://parks.canada.ca/pn-np/nl/terranova/nature/ciel-sky) | HTML headings and location list for Sandy Pond, Ochre Hill, Blue Hill and Visitor Centre | Designation supplies no entry or parking permission |
| [Hours](https://parks.canada.ca/pn-np/nl/terranova/visit/heu-hou) | Facility headings, seasonal date intervals, weekday and local clock text, exceptions and contact advice | Facility-specific hours cannot establish road access. Published season does not confirm January access |
| [Public bulletin](https://parks.canada.ca/pn-np/nl/terranova/info/bul/4a528f4a-7b3f-4a9e-bfca-7228062555be) | Title, issued date, end date and narrative scope | Hunting restrictions and visitor closures need separate interpretation. The footer modification date can disagree with issue date |
| [Park information](https://parks.canada.ca/pn-np/nl/terranova/info) | Links to notices, bulletins and contact information | Discovery is manual, pagination and completeness unverified |
| [Open data catalogue documentation](https://data-apca.opendata.arcgis.com/api/search/definition/) | Documented OGC Records search API | No hours or closure collection established. Catalogue existence cannot answer facility access |
| Retained local record | JSON sidecar plus evidence reference | Requires manual interpretation and receipt timestamp |

These primary references were checked on the audit date. Native pages have prose rather than stable field names, dimensional arrays or a published JSON schema. No guaranteed refresh, latency, immutable revision, archive, rate limit, error body or pagination contract was established. An inaccessible page is unknown access. A 200 response alone does not establish current notice completeness. Registered free, paid and trial API tiers were not found for this use case. Reservation services and map catalogue searches do not establish nighttime entry.

The hours page lists a seasonal schedule and variable hours. The bulletin inspected describes a hunting program with an October 2026 issue date and January 2027 end date. It is evidence for interpreting scope carefully, not a blanket visitor closure. No real closure or actual site availability is inferred for the synthetic example night.

## SDK and reader choice

Searched official viewing, hours, information and bulletin pages, Parks Canada's open data API documentation and public SDK search on 2026-12-21. No provider or community client supporting Terra Nova facility closure semantics was verified. An ArcGIS or OGC client would query catalogue metadata, with dataset coverage still unverified. Do not infer support from a generic client. Maintenance, licence and auth of a dedicated closure SDK remain unknown.

Use Python's maintained standard-library [json](https://docs.python.org/3/library/json.html) local reader under the Python Software Foundation licence. [CPython source and licence](https://github.com/python/cpython) provide maintenance and licensing evidence. The local reader needs no account and makes no requests. Its input is the analyst-created [fixture](fixture.json), its output is a list of dictionaries preserving original statement and provenance. It is not an HTML extractor. [recipes.py](recipes.py) rejects malformed records and timestamps. [record.schema.json](record.schema.json) is the machine-readable local contract. No dependencies or raw HTTP are needed for this research.

## Local fields and time

Every record requires facility and statement strings, an evidence URI, kind (designation, hours or closure), local revision identifier, nullable published/received/start/end UTC instants and nullable allowed flag. Missing provider dates stay null. The record schema makes unknown explicit. Analysts must preserve original date-only text in statement and document any timezone conversion before entering instants. Local clock descriptions use America/St_Johns, with daylight saving rules for the effective date. No assumption that a date-only end means midnight UTC is allowed.

For #16, received is actual first acquisition time recorded by the adapter. Published is provider publication only when evidenced. Start/end describe applicability, not forecast lead. Revision is a local evidence identifier unless a provider version exists. Facility needs an independently verified spatial identifier. No site coordinates are invented. Members, model runs and scientific units are inapplicable. These records are administrative context. A footer date is not a release or receipt guarantee. Retain raw evidence references and interpretation history before replay. Missing receipt makes a record ineligible for the historical cutoff.

## Cost and rights

Dry assumptions as of 2026-12-21, no provider calls or spending. One lookup reviews three pages plus k linked notices. Let B be their combined returned bytes and P parse/review CPU time. Reads at the provider are unknown, returned bytes B, requests 3+k. Thirty daily lookups use 30(3+k) requests and 30B returned bytes, seven-day retained copies need at most 7B plus metadata. Local sidecar reader uses zero network requests and bytes, and local disk/CPU only. Egress, storage, review labour and compute prices are unknown in CAD, as are service quotas, reset periods and overage triggers. Public page access does not establish a zero total cost or redistribution licence. Confirm applicable website terms and retention permissions before storing page copies or publishing extracts. No billing account requirement was evidenced for reading the public pages.

## Proof and acceptance

Run `python3 -B docs/experiments/source-parks/proof.py` from repository root. All values in fixture.json are invented. At cutoff 2027-01-10T00:00:00Z and visit 02:00Z, a dated closure excludes Synthetic Pond. A designation alone and missing hours return unknown. A closure first received at 00:10 cannot change the earlier decision. An unavailable or over-quota primary route uses only eligible retained evidence, otherwise unknown. Missing receipt remains unknown. Wrong facility, expired closure and malformed timestamp cases are covered. Expected outcomes equal actual outcomes in the offline proof.

Validate the sidecar with JSON Schema Draft 2020-12. Native HTML parsing, live notice completeness, licensing, SDK interoperability and real facility access remain unverified. No measured skill is asserted. Reverse the manual-route recommendation only after a documented source supplies facility scope, effective intervals, publication history and access rights.

## Availability extension

Keep manual access context and abstain on unknown nighttime entry. See the [dated forward coverage and archive review](availability.md) and [route dispositions](dispositions.csv). The extended offline proof checks route integrity and both comparison-site identities without claiming real access.
