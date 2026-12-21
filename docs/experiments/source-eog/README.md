# EOG nighttime radiance interfaces

Research for #88 and #50, checked 2026-12-21. Handoff to #26. All samples are synthetic. No provider data or SDK execution was used.

[Routes](routes.csv), [token API](auth/README.md), [pixel schema](pixel.schema.json), [fixture](fixture.json) and [proof](proof.py) are the artifacts. The schema describes a local extracted pixel sidecar. Native delivery is raster data. No verified point-query API or stable individual object path was obtained. Download directory access failed through the research browser. This limits the completeness of the download contract.

## Evidence and route choice

[EOG product documentation](https://eogdata.mines.edu/products/vnl/) describes monthly compressed GeoTIFFs with radiance and observation-count layers in geographic coordinates. Monthly configurations differ in treatment of stray light. Annual v2.2 is another edition and must retain its year. Zero counts mean unknown support. The documented raster resolution is 15 arcseconds. Unit is nW/cm²/sr. File contents include avg_rade9h, cf_cvg and cvg. Dimensions, dtype, nodata and exact tile bounds must be read from each file. Do not assume zero radiance is nodata.

[EOG registration guidance](https://eogdata.mines.edu/products/register/) now states that programmatic OpenID access requires a paid subscription from June 1, 2026. Free registration is described for interactive access. Prices, commercial eligibility, quota/reset, overage and redistribution of each selected edition need confirmation. [Product-specific licensing](https://eogdata.mines.edu/files/EOG_products_CC_License.pdf) must be checked before collection. A general CC statement does not establish rights for every product.

| Route | Use | Limits |
|---|---|---|
| Registered monthly download | Preferred static context after rights verification | Preserve month, configuration and counts. Actual download path/auth response unverified |
| Annual v2.2 download | Alternative long-term context | Cannot replace monthly variation or tonight's lighting |
| Paid automated download | Candidate recurring acquisition | Token subset documented, object listing and pricing unresolved |
| Query/display | No verified point API | Abstain from inventing a query endpoint |
| Local cached files | Replay baseline | Requires edition, original metadata and receipt audit |

No live-night brightness claim is supported. Historical replay uses a previously received monthly edition. If unavailable or over quota, retain a qualified cache or abstain. Switching to annual data changes temporal meaning and cannot silently preserve the answer.

## Native file and client contract

Use `rasterio.open(local_path)`, inspect `crs`, `transform`, `width`, `height`, `dtypes` and `nodata`, then `sample([(longitude, latitude)], masked=True)` on matching radiance and count rasters. Check both rasters have identical transforms and dimensions. Band values become numeric sidecar fields, never imply the provider returns JSON. Reject missing count files, mismatched grids, out-of-bounds coordinates and malformed rasters. Masked radiance remains unknown. No exact binary file was validated here.

| Client | Maintainer and maintenance evidence | Authentication and coverage | Recommendation |
|---|---|---|---|
| Python Requests | EOG's own registration recipe uses Requests | Form POST and bearer download, no product SDK | Follow documented recipe after subscription approval |
| Python Rasterio | [Rasterio repository](https://github.com/rasterio/rasterio), BSD-3-Clause, [stable 1.4.4 docs](https://rasterio.readthedocs.io/en/stable/quickstart.html) | Local GeoTIFF reader, no EOG account handling | Preferred decoding client |
| geowrangler | [Nightlights client documentation](https://geowrangler.thinkingmachin.es/datasets_nightlights.html) | Community retrieval wrapper | Candidate only, current auth compatibility, release and licence unverified |

Provider product and registration pages and community documentation were searched. No supported dedicated EOG SDK was verified. The provider's Requests example is the simplest documented transport. Native reader pseudocode above is unexecuted. The offline reader tests the local sidecar only.

## Cost and acquisition behavior

Checked 2026-12-21. Prices and currency are unknown. Let B be compressed bytes for radiance plus counts, U uncompressed bytes, P subscription price and R retained versions. A cold lookup needs one token exchange and at least two file reads, returning B bytes while decoding up to U locally. A baseline of thirty uncached daily lookups uses 30 token requests plus 60 file reads and 30B transfer, excluding discovery, retries and token renewal. Seven-day retention uses up to 7B compressed storage plus working U. A monthly cache can reduce this to one edition fetch and 30 local samples. Actual object packaging changes request count. Compute, egress and storage rates remain unknown, so total is P + transfer + compute + storage. No no-charge automated baseline is established. Do not start collection with an unknown budget.

There is no documented listing pagination contract in this research. Objects may require whole-file downloads, range support unverified. Publication latency and archive completeness unknown. Retry transient failures with a bounded delay only after status behavior is established. Authentication failures require account correction. Stop on quota failures. The token is documented as lasting five minutes. Error body schema and rate-limit headers remain unspecified.

## Time mapping and proof

Edition and file name identify product version. Monthly/year coverage maps to a contextual validity period, never target-night validity. Provider issue time and publication time remain unknown unless supplied separately. Actual first receipt is adapter-generated UTC, revisions need preserved object identity and checksum. Sites use east-positive longitude and latitude. Ensemble member is not applicable. No percentage skill estimate follows from these inputs.

The synthetic fixture places a monthly pixel at St. John's (-52.71, 47.56). Whitbourne (-53.55, 47.42) is another illustrative lookup and requires its own matched count/radiance extraction. Decision is 2027-01-10 00:00 UTC, target 02:00 UTC. A version received at 00:10 is excluded. Missing publication remains null and missing receipt prevents replay eligibility.

Run `python3 -B docs/experiments/source-eog/proof.py`. Expected and observed PASS covers ten observations, zero observations, annual year preservation, late and unknown receipt, unavailable/over-quota cache fallback and invalid counts. Validate pixel.schema.json against fixture.json with JSON Schema Draft 2020-12. Run `python -B scripts/source_contracts/validate.py docs/experiments/source-eog/auth` in the shared validator environment. Live payload, pricing, binary metadata and SDK fidelity remain blockers for operational use.

## Availability extension

Keep monthly lighting context and an explicitly annual fallback. Defer automated and query routes. The [availability review](availability.md) separates retrospective editions from forward coverage and exact replay. The [four route recommendations](dispositions.csv) retain the original route identities. The offline proof also checks two-site revision cutoffs and recommendation integrity.


## Client and budget review completion, 2026-12-21

The following evidence supplements the initial client matrix. Documentation was checked without installing software or retrieving provider data. Package licences cover code and do not grant raster redistribution rights.

| Client and route | Maintainer, licence and maintenance evidence | Authentication, cost and coverage |
|---|---|---|
| Requests, Python, automated monthly/annual retrieval | Python Software Foundation repository [psf/requests](https://github.com/psf/requests), maintained by Ian Stapleton Cordasco and contributors. [PyPI](https://pypi.org/project/requests/) records Apache-2.0 and 2.34.2 dated 2026-05-14 | No package charge. Implements the provider's form POST and bearer GET recipe. Paid EOG credentials required for programmatic use. It does not decode GeoTIFF or preserve edition metadata automatically |
| Geowrangler, Python, community nightlights retrieval | Thinking Machines Data Sciences, [repository](https://github.com/thinkingmachines/geowrangler), MIT. [Registry](https://pypi.org/project/geowrangler/) records 0.6.0 dated 2026-12-14, following 0.5.1 dated 2024-09-10 | No package charge. [Nightlights documentation](https://geowrangler.thinkingmachin.es/datasets_nightlights.html) supplies EOG retrieval helpers. Compatibility with the June 2026 paid-client credentials remains untested. Do not assume it supplies a matched monthly count layer |
| Rasterio, Python, local monthly/annual cache | Rasterio maintainers, BSD-3-Clause, repository and versioned documentation in the original matrix | No package charge or remote authentication for local files. Reads raster metadata and masked samples. Native file decoding remains untested here. Acquisition and subscription handled separately |
| Query/display or generated client | EOG product and registration pages, Geowrangler module documentation and both registry entries were searched on this date | No dedicated provider SDK or documented point-query schema was found in those sources. No generated client is recommended. This bounded search does not establish universal absence |

Use Requests for the documented transport only after confirming entitlement and exact file paths. Its `post(..., data=params)` returns token JSON, then `get(..., headers=...)` returns file bytes. Check status, token presence, content type and byte limits before writing. Authentication or quota failure must stop acquisition and leave cached evidence unchanged. Rasterio then verifies the paired file grids and masks as described above. This trace is documentary pseudocode, and the existing proof validates synthetic sidecars only.

For comparable dry workloads let Fm/Fa be the file count for one matched monthly/annual edition, Bm/Ba its compressed bytes and Um/Ua its decoded bytes. Count both sites in the same edition once when they share tiles, otherwise sum the tile pairs. Let D be discovery/login requests and T token exchanges. Actual values are unknown. The illustrative two-file case gives F=2, but is not a verified packaging contract. Every daily lookup below is deliberately cold, with no retries. A qualified fixed-edition cache reduces network acquisition to once.

| Route and tier | One lookup requests and returned bytes | Thirty daily lookups | Seven-day retained bytes | Client reads and compute |
|---|---|---|---|---|
| Monthly registered interactive | D+Fm, Bm plus unknown page overhead | 30(D+Fm), 30Bm plus overhead | 7Bm, plus Um workspace | Read/decompress up to Um each lookup, 30Um total. CPU duration unmeasured |
| Annual registered interactive | D+Fa, Ba plus unknown page overhead | 30(D+Fa), 30Ba plus overhead | 7Ba, plus Ua workspace | Up to Ua per lookup, 30Ua total. Annual vintage stays explicit |
| Paid programmatic monthly or annual | D+T+F, B plus token/page overhead | 30(D+T+F), 30B plus overhead | 7B, plus U workspace | Up to U each, 30U total. Token renewal may increase T |
| Query/display, unverified | Requests and bytes unknown | 30 times unknown lookup workload | Unknown | No numerical reader or point API established. Abstain |
| Local synthetic fixture or eligible fixed cache | Zero remote requests and bytes | Zero remote requests and bytes, 30 local samples | One fixed B, not seven duplicate editions | At most U per full decode, block sampling may read less. Fixture uses its JSON file size |

Provider storage reads are unknown for all remote routes. Returned bytes are not proof of provider bytes read. Range support is unverified, so no small-transfer claim follows from selecting two pixels. The seven-edition storage figures are conservative distinct-version budgets, contingent on permitted retention. Repeated identical editions can be deduplicated. Monetary total is subscription plus network, compute and storage charges at the user's chosen host. Rates, currency and price date are unknown as of 2026-12-21. Local fixtures have inapplicable provider billing, quota and reset terms, while host resource costs remain environment-dependent.

The [registration guidance](https://eogdata.mines.edu/products/register/) confirms free account registration and paid programmatic access, including a non-commercial subscription path. It does not establish a free automated allowance. For interactive monthly and annual routes, selected-product entitlement, billing-account requirements beyond registration, quotas, reset periods and trial allowances remain unknown. For paid automation, payment and assigned credentials are required, while subscription amount, commercial eligibility, usage allowance, reset period and overage trigger remain unknown. Query access has no verified tier. No trial credit is included in these estimates. Product-specific storage and redistribution rights remain subject to the licensing check above.

The offline proof still reproduces monthly support, annual vintage, zero-count unknowns, unavailable/quota fallback and late-receipt isolation. These documentation repairs do not validate live authentication or scientific skill.
