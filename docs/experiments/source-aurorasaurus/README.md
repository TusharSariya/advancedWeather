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

[Provider notebooks](https://github.com/aurorasaurus/Aurorasaurus_on_Jupyter) supply Python cleaning and visualization examples. They are the first client candidate for interpreting the released CSV. Their installed versions and runtime fidelity were not verified. The follow-up below verifies repository code licensing. No maintained retrieval SDK was established from the project announcement, repository, privacy policy and SDK search. Python csv.DictReader and json are standard-library local readers under Python's licence. They require no authentication or remote fees. CSV retrieval, downloads and API access remain unimplemented. A reader must preserve unknown columns and reject ambiguous time/label conversions rather than guess.

Run `python3 -B docs/experiments/source-aurorasaurus/proof.py`. It tests positive and negative labels, duplicate identity, missing reports, late and unknown receipt, outage fallback and malformed labels. JSON Schema validation of the fixture is also required with the shared environment's jsonschema package. Actual CSV parsing is a remaining integration check.

## Availability and budget

For #16, native id plus edition identifies the report. Observation start/end supply validity. Publication, source revision time and issue time remain unknown unless independently evidenced. received is adapter-generated UTC. Edition is retained provenance. Duplicates share identity even across mirrors. A revised report first received at 00:10 cannot affect a 00:00 decision. An absent report remains unknown. Crowd density and observer selection prevent interpreting counts as calibrated visibility probabilities.

Costs are dry formulas. For one retained CSV of B bytes, one download returns B bytes and requires local parsing CPU C. Thirty repeated downloads cost 30 requests, 30B transfer and 30C compute. Seven daily editions retain 7B plus metadata. Provider internal read bytes, auth requests, price/currency, egress, quota/reset and overage triggers are unknown. Public distribution does not establish zero total cost. No verified paid or trial route was found. A local retained edition needs no network but carries storage and processing cost. Stop on unknown entitlement, failed retrieval or incomplete coverage. A qualified cache may support historical analysis only. New documentation of an authorized live endpoint and consent-preserving fields could change this recommendation.

[Zenodo archive discovery](zenodo/README.md) now supplies a scoped metadata GET contract and offline recipe. Live collaborator access remains unverified. The current CSV dictionary still needs a verified edition-specific transcription from the paper and notebooks before adoption.

## Availability extension

The [2026-12-21 availability review](availability.md) recommends historical observation use, defers automated live ingestion and limits a cache fallback to received context. The [dispositions](dispositions.csv) cover all four existing routes. No report route establishes a two-hour forecast. The extended offline proof checks route integrity, receipt revisions, site identity and inappropriate future use.


## Review remediation, 2026-12-21

The offline route test now takes primary status as an input. An outage or quota failure excludes primary rows, selects only a received historical cache, and abstains if that cache is absent or first received after cutoff. Cached positives and explicit negatives retain their labels, mirrored IDs collapse, and absent observations remain unknown. This models retrospective context only. It does not supply an arrival-time forecast or establish the completeness of a cache.

### Client comparison

Documentation was checked on 2026-12-21. Software licences below do not grant rights to report data.

| Route and client | Language, maintainer and evidence | Maintenance and licence | Authentication, costs and coverage |
|---|---|---|---|
| Curated CSV interpretation, Aurorasaurus_on_Jupyter | Python, Aurorasaurus project, [repository and documentation](https://github.com/aurorasaurus/Aurorasaurus_on_Jupyter) | Repository shows 13 commits, pyproject and lockfile, Apache-2.0. Latest commit date and supported release remain unknown | Local notebooks need no API credentials. Local compute/storage cost applies. Cleaning and visualization examples, no verified live retrieval support |
| Curated CSV and retained extract, csv.DictReader | Python standard library, Python core team, [documentation](https://docs.python.org/3/library/csv.html), [source](https://github.com/python/cpython/blob/3.14/Lib/csv.py), [licence](https://docs.python.org/3/license.html) | Maintained with CPython, PSF licence. Current documentation provides DictReader | No authentication or network charge for local reading. Preserve strings, headers and unknown columns, then review edition-specific type conversion |
| Zenodo discovery and permitted file retrieval, Requests | Python, PSF Requests maintainers, [registry](https://pypi.org/project/requests/), [source](https://github.com/psf/requests), [provider examples](https://developers.zenodo.org/) | Registry reports 2.34.2 released 2026-05-14, Apache-2.0 | Public metadata request recipe has no token. Restricted files need separate entitlement. Package has no usage fee, endpoint/network costs and quotas remain separate. HTTP transport preserves JSON and headers but does not interpret report science |
| Website and collaborator API, no selected SDK | Project privacy policy, announcement and notebook repository reviewed above | No supported machine SDK or versioned public API established | Website is human context. Collaborator auth, licensing, costs and schema remain unknown. Abstain from automation |
| Community or generated clients | Search on 2026-12-21 for “Aurorasaurus SDK client Python library”, plus provider repository and Zenodo developer guide | Results were unrelated Aurora solar/SLAM products, not evidence of Aurorasaurus support. No verified product SDK or provider OpenAPI found | Negative search is bounded, not an exhaustive absence claim. A generated client cannot establish an undocumented collaborator contract |

Use standard-library CSV parsing for a reviewed retained edition. The [offline metadata recipe](zenodo/recipes.py) plans the documented record URL and preserves extra fields in read(). The HTTP path would be Requests get(plan()['url'], headers=plan()['headers'], timeout=30), followed by raise_for_status(), JSON parsing and read(). Record complete receipt after the body and keep headers, edition and checksum in a sidecar. On 429, timeout or invalid metadata, use the tested cache-or-abstention path. This is pseudocode, remote execution remains untested. A token must never be inferred from the public recipe. CSV conversion and metadata retrieval have separate failure checks.

### Comparable dry budgets

All sizes and CPU times below are variables, not measurements. A lookup occurs once daily for 30 days with seven retained daily editions. Let H be all website bytes per visit including subresources, P requests and J bytes for one collaborator response set including pagination, M bytes for record metadata, B bytes for the reviewed CSV, S bytes of local provenance, and C the appropriate local CPU seconds per lookup.

| Route | One lookup requests and returned bytes | Thirty days requests and transfer | Seven-day retention and compute | Provider read, prices and quota conditions |
|---|---|---|---|---|
| Website | W requests, H bytes, both unknown | 30W, 30H | 7H only if retention allowed, 30C browser CPU | Provider internal reads unknown. Published access fee, currency, rate/reset and overage unknown. Do not scrape without a verified contract |
| Collaborator API | P plus unknown auth overhead, J bytes | 30P plus auth, 30J | 7J + sidecars if permitted, 30C | All provider reads, entitlement, billing account, quotas/reset, currency and overage terms unknown. No paid/trial tier verified |
| Curated CSV via Zenodo | 1 discovery + 1 file GET, M+B | 60 GETs, 30(M+B) for repeated full reads | 7(B+M+S), 30C parsing | Provider internal reads unknown. Actual egress/storage rates, currency and quota scope/reset unverified. Do not infer no-charge transport from public metadata |
| Pinned historical CSV reused locally | Initial 2 GETs, then 0 on local lookup | 2 GETs total, M+B once | B+M+S for one edition, 30C | Explicit optimization for fixed edition. No new reports appear without a new verified edition |
| Synthetic retained fixture | 0 network requests, 0 network bytes | 0, 0 | Local B+S for fixed fixture, 30C | Provider billing, currency, auth, remote quota and overage inapplicable. Local CPU/storage rates depend on environment |

Transfer excludes HTTP headers and retries. Downloads read B bytes locally even if the selected result has only b bytes. At local rates e per transferred byte, s per byte-month and c per CPU second, repeated CSV cost is 30(M+B)e + 7(B+M+S)s + 30Cc, plus any unknown provider fee. Peak retained bytes use seven editions, not thirty. Rate values, currency and price date are unknown as of this audit. Stop at quota or entitlement failures, with no paid fallback or retry budget assumed. Versioned dataset rights still need confirmation before retaining actual reports.

The corrected proof passed all existing label, availability and metadata checks plus status-driven primary outage/quota, cache absence, late or missing receipt and unknown-status cases. All inputs remain invented.
