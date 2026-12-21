# Black Marble access research

Checked 2026-12-21 for #87 and #50. Handoff to #26. This is documentation research with synthetic checks. No provider payload, live API call or measured forecast skill was tested.

The baseline candidate is registered LAADS file download, retaining the original HDF5 file and its metadata. [LAADS contract](laads/README.md) describes the verified file endpoint. [Routes](routes.csv) records candidates. Earthdata search through earthaccess is a convenient discovery candidate, with product availability still to confirm. Subsetting remains a candidate until the exact Black Marble collection, QA retention and source-age retention are established. No paid or trial tier was verified.

[Collection 2 guide](https://landweb.modaps.eosdis.nasa.gov/data/userguide/BlackMarbleUserGuide_Collection2.0_20241203.pdf) documents VNP46A2 moonlight-adjusted daily products and gap-filled layers. Preserve raw SDS values, fill values, scale and offset attributes, QA, snow flags, grid and source age. Daily and gap-filled radiance must remain separately identified. Lunar adjustment does not measure the observer's sky brightness. Exact Collection 2 SDS paths, dimensions, flag bit masks and attribute scaling need payload validation before adoption. The synthetic scale 0.1 and fill 65535 in this report are declared fixture parameters, not assertions for every product layer.

## Routes and clients

| Route | Client and method | Evidence and limit |
|---|---|---|
| Earthdata discovery/download | Python earthaccess `search_data(short_name='VNP46A2', temporal=('2027-01-09','2027-01-10'), bounding_box=(-53.55,47.42,-52.71,47.56))`, then `download(results)` | [Search documentation](https://earthaccess.readthedocs.io/en/stable/user/explanation/search/) and [download documentation](https://earthaccess.readthedocs.io/en/latest/user/howto/download-to-local-machine/) checked. SDK returns granule objects then local filenames. These are not the HTTP wire JSON. Collection/version and actual coverage must be selected and verified. |
| LAADS archive | Provider documents wget/curl with bearer token | [Quick start](https://ladsweb.modaps.eosdis.nasa.gov/tools-and-services/api-v2/quick-start-guide/) checked. No dedicated provider Python SDK verified in the guide. Use maintained transport only after SDK route is assessed. |
| Local HDF5 | h5py candidate | Reader only. Exact dataset-path recipe and installed-version fidelity remain untested. |
| Subsetting | earthaccess documentation mentions transformation services | No Black Marble-specific subset service contract verified. Abstain until product support and QA preservation are demonstrated. |

[earthaccess repository](https://github.com/earthaccess-dev/earthaccess) shows ongoing development and MIT licensing. Its documentation requires Earthdata login for downloads and permits anonymous searching. No package was installed for this work. SDK release pin, rate-limit behavior and LAADS compatibility require verification. No provider API pagination contract is claimed for the unverified discovery route. This is a scoped LAADS file contract, with explicit gaps for discovery and subset APIs.

## Budget and rights

All estimates are dry. Let G be total downloaded granule bytes covering both example sites, M the discovery bytes and R the discovery request count. One daily lookup requires R+number-of-granules requests, reads G+M bytes and returns G+M bytes to the local client before extraction. Thirty lookups require 30(R+number-of-granules) requests and 30(G+M) bytes without deduplication. Seven-day retention is 7G plus metadata. Local extraction CPU depends on compression and chosen SDS. A tiny returned pixel does not imply a tiny server read. Provider service price, enforced quotas/reset, egress and storage rates are unverified as of 2026-12-21, with currency and overage trigger unknown. Do not infer zero total cost from public NASA access. Confirm data-use/citation terms in guide section 8 before redistribution. No billing-account requirement was established for a paid subset service.

## Time, quality and replay

Map product collection and original filename to source version, granule observation day to validity, processing timestamp to issue candidate and actual first receipt to availability. Publication time remains unknown when absent. Preserve later reprocessing as a separate revision. No ensemble member applies. Site coordinates are illustrative east-positive degrees and extraction metadata must retain the native grid. Store native radiance units, QA and gap-fill age alongside the result. Missing metadata remains unknown. Neither catalogue timestamps nor gap filling establish first availability. The target 2027-01-10 02:00 UTC is future relative to the synthetic 00:00 decision, and this historical context does not assert coverage then.

For live use, abstain on missing/failed QA or unverified source age. On primary failure or quota exhaustion, a previously received, quality-checked original granule may supply historical context with its age visible. Otherwise return unknown. Subset or composite fallback cannot silently replace the daily product. Historical replay requires a preserved receipt log and original revision. Future validation could establish a subset route that preserves all these fields.

Run `python3 -B docs/experiments/source-black-marble/proof.py`. Expected and actual results pass for raw 20 yielding 2, fill rejection before scaling, retained three-day age, rejection of receipt at 00:10 and missing receipt, and unavailable-primary abstention. [Fixture](fixture.json) is wholly synthetic. Native HDF5 parsing, SDK execution, endpoint headers/error envelopes, SLA, quotas, historical archive completeness and local coverage remain unverified.

## Additional verified shapes

[CMR granule discovery](cmr/README.md) now has a scoped standalone contract. Collection coverage and SDK wire-format parity remain untested.

The Collection 2 guide tables 8–10 identify `DNB_BRDF-Corrected_NTL` and `Gap_Filled_DNB_BRDF-Corrected_NTL` as float32 radiance with fill -999.9 and scale 1. `Latest_High_Quality_Retrieval` is uint8 age in days, fill 255. `Mandatory_Quality_Flag` is uint8, 0 high quality, 1–5 poor quality, 255 missing. `Snow_Flag` is uint8 with 0 clear, 1 snow/ice, 255 fill. `QF_Cloud_Mask` is uint16 with fill 65535. These are Collection 2 semantics and differ from the synthetic scaled-integer acceptance fixture. Layer path hierarchy, axis ordering and actual attribute values still require inspection of a permitted file.

## Availability recommendation

Use Black Marble for historical lighting context only. The [availability review](availability.md) separates daily observation cadence from delivery and future coverage. [Route dispositions](dispositions.csv) retain LAADS, use discovery as a fallback and defer subsets. The extended offline proof checks paired-site receipt cutoffs and recommendation integrity.

## Review completion, 2026-12-21

The failure proof now changes primary route status independently of pixel validity. A valid primary returns both sites only when available. Unavailable and over-quota routes use an eligible retained original or abstain. Late receipt, absent receipt, failed QA, wrong product, fill, excessive age and a missing site each prevent cache use. The three-day source age survives fallback. These are synthetic outcomes with no live quota test.

| Client / route | Maintainer, language and dated evidence | Licence, authentication and costs | Coverage and recommendation |
|---|---|---|---|
| earthaccess for Earthdata discovery and downloads | earthaccess-dev, Python, [repository](https://github.com/earthaccess-dev/earthaccess) and maintained documentation checked 2026-12-21 | MIT; anonymous discovery and Earthdata login for protected downloads; service and local resource costs remain route-specific | Prefer documented search/download methods after collection support is verified. A client alone does not establish LAADS endpoint parity. |
| h5py for local original granules | h5py developers, Python/Cython, [repository](https://github.com/h5py/h5py) and [3.16.0 documentation](https://docs.h5py.org/en/stable/) checked 2026-12-21 | BSD-3-Clause; local file permissions, no network login or service quota for local reads; local CPU/storage costs unknown | Decode a previously permitted HDF5 file, preserving raw arrays and attributes before masking/scaling. The library does not retrieve a granule or verify Black Marble science semantics. |
| LAADS documented transport | NASA LAADS [quick start](https://ladsweb.modaps.eosdis.nasa.gov/tools-and-services/api-v2/quick-start-guide/), previously checked this audit | Bearer credentials required for protected files; transport client software and NASA payload rights are separate | Provider guide documents wget/curl. No dedicated Black Marble SDK established. Prefer earthaccess only where its provider coverage is confirmed. |
| Generated discovery client or subset client | The scoped [CMR contract](cmr/README.md) and earthaccess documentation are the inspected candidates | Generated client licence and service authentication depend on generator and selected service; unverified | No generated package with demonstrated Black Marble subset QA/age preservation was identified in these sources. Abstain on subset substitution. |

This bounded search examined the LAADS guide, earthaccess repository/search/download documentation and h5py repository/documentation. It identified retrieval and local decoding candidates but no verified dedicated Black Marble or subset SDK. It does not establish that none exists. No package was installed. A future local reader should use `h5py.File(path, 'r')`, inspect group names and dataset attributes, retain original bytes, grid, QA and age, and reject missing required datasets. File errors or incompatible attributes require abstention. Exact native paths and runtime fidelity remain pending permitted payload inspection.

For comparable dry budgets let N be granule count for both sites, G their total compressed bytes, D discovery response bytes, q discovery pages, U returned subset bytes, j job/poll/result requests and C retained cache bytes. All represent one daily lookup without retries. Provider internal reads remain unknown. Compressed HDF5 bytes read during local extraction depend on chunking and selected datasets.

| Route | One lookup requests / returned bytes | Thirty daily lookups | Seven-day retained bytes | Compute and client reads |
|---|---|---|---|---|
| LAADS originals with known file identifiers | N / G, plus discovery if needed | 30N / 30G, plus discovery | 7G plus provenance | Download G, then selected HDF5 chunks; decompression CPU unknown |
| Earthdata search then originals | q+N / D+G | 30(q+N) / 30(D+G) | 7(D+G) plus provenance | Search parsing plus original-file extraction; SDK pagination overhead unknown |
| Subset service candidate | j / U plus discovery, unverified | 30j / 30U plus discovery | 7U plus metadata if retention permitted | Provider read/compute can exceed returned U; QA and age preservation unverified |
| Retained synthetic fixture and proof | 0 network / 0 network bytes | 0 network requests | C local bytes, shared fixed fixture | Read C locally; network authentication, quota and overage inapplicable |

No numerical price is inferred. As of 2026-12-21, provider price, quota scope/reset, eligibility, billing-account requirement for subsets, storage/egress tariffs, currency and overage triggers remain unverified. Local storage cost is retained byte-months times the user's storage rate, local compute is CPU-hours times its rate, and transfer is returned bytes times the applicable network rate. Rates and actual sizes are unknown. Trial allowances are not assumed. Cached fixtures cite this synthetic specification and have no external transfer. Documentation and software licences do not grant payload redistribution rights.
