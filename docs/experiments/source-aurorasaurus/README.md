# Aurorasaurus report interfaces

Checked 2026-12-21 for #83 and #50. Handoff to #29 and #35. Recommend a pinned, reviewed historical CSV with Python's csv reader. Live automated access remains blocked by missing public contract and entitlement evidence. No provider reports were downloaded.

The [project release announcement](https://blog.aurorasaurus.org/?p=2520) links a curated 2014–2025 dataset, cleaning notebooks and an accompanying paper. Its [Zenodo record](https://zenodo.org/records/16783265) failed to open in the research browser, including a second attempt through the project's link. Exact edition, filenames, checksums and reuse terms need verification before retrieval. The announcement describes removing incomplete and duplicate observations. This selection changes the reporting population.

The [provider paper](https://www.frontiersin.org/journals/astronomy-and-space-sciences/articles/10.3389/fspas.2026.1883317/full) describes a cleaned CSV ordered by time_start, covering August 2014 through August 2025. This is historical evidence with no January 2027 coverage promise. Its complete current column dictionary remains to be transcribed and verified.

The [earlier technical documentation](https://ntrs.nasa.gov/api/citations/20190002362/downloads/20190002362.pdf) documents separate web observations and social reports, raw and cleaned files, and native columns id, see_aurora, time_start, time_end, st_y and st_x. It describes obscured coordinates and quality filtering of negative observations. Preserve the edition and cleaning policy. A negative report filtered for cloud conditions cannot represent every unsuccessful observation.

The [privacy policy](https://blog.aurorasaurus.org/?page_id=1064) describes limited collaborator API access. It supplies no public endpoint, parameter, response, pagination or error contract. No OpenAPI is asserted for that interface. Research and redistribution permission must be established separately. The public website is a reporting/display interface whose internal calls have no verified stable contract here.

| Route | Role | Limit |
|---|---|---|
| Public website | Human context and submission | Unknown refresh completeness and machine contract |
| Collaborator API | Candidate live reports | Access, schema, auth, quota and archive unverified |
| Curated Zenodo CSV | Historical baseline | Fixed coverage and selection policy, version and rights need confirmation |
| Retained local extract | Replay after receipt | Cannot create coverage or consent |

## Local record and client

[Schema](record.schema.json) defines a structured local sidecar containing a selected native-field slice and adapter provenance. [Fixture](fixture.json) contains only invented observations and illustrative coordinates. It is not a provider wire response or a full current CSV schema. Native scalar type encodings, null markers and date formatting remain unverified. The local recipe requires explicit UTC strings and boolean labels after reviewed conversion. st_x is east-positive longitude and st_y latitude in degrees. No array grid or member applies.

[Provider notebooks](https://github.com/aurorasaurus/Aurorasaurus_on_Jupyter) supply Python cleaning and visualization examples. They are the first client candidate for interpreting the released CSV. Their installed versions, licence and runtime fidelity were not verified. No maintained retrieval SDK was established from the project announcement, repository, privacy policy and SDK search. Python csv.DictReader and json are standard-library local readers under Python's licence. They require no authentication or remote fees. CSV retrieval, downloads and API access remain unimplemented. A reader must preserve unknown columns and reject ambiguous time/label conversions rather than guess.

Run `python3 -B docs/experiments/source-aurorasaurus/proof.py`. It tests positive and negative labels, duplicate identity, missing reports, late and unknown receipt, outage fallback and malformed labels. JSON Schema validation of the fixture is also required with the shared environment's jsonschema package. Actual CSV parsing is a remaining integration check.

## Availability and budget

For #16, native id plus edition identifies the report. Observation start/end supply validity. Publication, source revision time and issue time remain unknown unless independently evidenced. received is adapter-generated UTC. Edition is retained provenance. Duplicates share identity even across mirrors. A revised report first received at 00:10 cannot affect a 00:00 decision. An absent report remains unknown. Crowd density and observer selection prevent interpreting counts as calibrated visibility probabilities.

Costs are dry formulas. For one retained CSV of B bytes, one download returns B bytes and requires local parsing CPU C. Thirty repeated downloads cost 30 requests, 30B transfer and 30C compute. Seven daily editions retain 7B plus metadata. Provider internal read bytes, auth requests, price/currency, egress, quota/reset and overage triggers are unknown. Public distribution does not establish zero total cost. No verified paid or trial route was found. A local retained edition needs no network but carries storage and processing cost. Stop on unknown entitlement, failed retrieval or incomplete coverage. A qualified cache may support historical analysis only. New documentation of an authorized live endpoint and consent-preserving fields could change this recommendation.

[Zenodo archive discovery](zenodo/README.md) now supplies a scoped metadata GET contract and offline recipe. Live collaborator access remains unverified. The current CSV dictionary still needs a verified edition-specific transcription from the paper and notebooks before adoption.

## Availability extension

The [2026-12-21 availability review](availability.md) recommends historical observation use, defers automated live ingestion and limits a cache fallback to received context. The [dispositions](dispositions.csv) cover all four existing routes. No report route establishes a two-hour forecast. The extended offline proof checks route integrity, receipt revisions, site identity and inappropriate future use.
