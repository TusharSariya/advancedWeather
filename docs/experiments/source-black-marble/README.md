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
