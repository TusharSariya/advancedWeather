# Daily snow interface research

Checked 2026-12-21 for #89 and parent #50. Recommend Earthaccess discovery followed by pinned original granules and a local HDF reader. No provider data was requested. No coverage or measured forecast skill is established for January 2027.

The [CMR contract](cmr/README.md) covers metadata discovery. [Routes](routes.csv), [synthetic cell](fixture.json), [cell schema](cell.schema.json) and [proof](proof.py) provide the remaining handoff to #27. Distribution URLs, hosted subset compatibility and native HDF group paths remain blockers to a complete retrieval contract. Do not deploy this research as an adapter.

| Route | Result and limitation |
|---|---|
| NSIDC original granules | Preferred source after authenticated discovery. Preserve native arrays and QA. Actual authenticated redirects and download errors untested. |
| Earthdata CMR | Anonymous metadata search described by OpenAPI. It does not itself return snow pixels. |
| Hosted subset | Candidate only. No verified MOD10C1 007 service or subset contract found in consulted references. Abstain until confirmed. |
| MOD10C1 061 | Documented older HDF-EOS2 collection. Distinct calibration and format prevent silent fallback from 007. |

The [Version 7 guide](https://nsidc.org/sites/default/files/documents/user-guide/mod10c1-v07-userguide.pdf) documents daily global HDF-EOS5 uint8 arrays, 3600 by 7200 cells at 0.05 degrees. Preserve Day_CMG_Snow_Cover, Day_CMG_Cloud_Obscured, Day_CMG_Clear_Index and Snow_Spatial_QA. Snow percentages 0–100 become fractions. Values 107,111,237,239,250,253,255 indicate nonpercentage states. Code 250 is cloud-obscured water. QA 0–4 grades retrieval quality, with further special codes. Local acceptance conservatively accepts QA 0–1. Synthetic sidecar extraction is tested, actual HDF parsing remains untested. Guide filename prose has an hdf/h5 inconsistency, so use discovery URLs rather than constructing names.

[Version 61](https://nsidc.org/data/mod10c1/versions/61) uses HDF-EOS2 and daily 0.05 degree cells. Its archive dates must be checked per requested granule. Collection 007 availability, timeliness and exact download host remain unverified. The January 9 acquisition supplies historical context for a January 10 02:00 UTC target, with decision cutoff 00:00 UTC. It cannot certify current ground state at either illustrative site.

| SDK or reader | Evidence and recommendation |
|---|---|
| earthaccess, Python | [Maintainer repository](https://github.com/earthaccess-dev/earthaccess), MIT, active public repository checked on audit date. search_data returns client DataGranule objects, distinct from CMR JSON. login and download support authenticated retrieval. Version and runtime behavior were not tested. Prefer this client. |
| HDF reader | HDF-EOS5 requires an HDF5-capable local reader with group inspection. No product-specific supported Python reader was verified. Read arrays with metadata before selecting cells. The committed reader tests extracted synthetic records only. |
| Hosted subset client | No verified client-product pairing. No raw subset API recommendation. |

Costs are dry planning estimates with no purchased service. Let M be discovery metadata bytes and B the compressed granule bytes, both unmeasured. One daily lookup requires at least one search plus one download, plus authentication, redirects and pagination. Thirty days require at least 60 requests and 30(M+B) returned bytes. Seven-day retained original files require 7B bytes plus metadata. Provider bytes read, compression, local decode compute, egress prices and storage prices are unknown. Registered NASA distribution is the no-charge candidate, but terms, quotas, reset periods and billing requirements were not independently verified here. No paid tier or trial is recommended. Local hosting incurs user storage and compute. Stop on quota or unavailable data and retain an explicitly dated prior observation only as historical context. Retry policy and permission to redistribute original granules require verification. Cite product and subset as directed by its guide.

For #16, acquisition day maps to validity interval, collection plus granule identity maps to release identity, production metadata maps to production time when present. Publication and first receipt remain separate. Receipt is adapter-generated UTC and unknown if absent. CMR updated is catalog modification, never proof of first availability. Preserve revision and QA, cell position and units. Member is inapplicable to this observation. A 00:10 receipt is excluded from the 00:00 decision. Gap fills cannot replace current observations. Unknown, cloud and outage result in abstention.

Run `python3 -B docs/experiments/source-snow/proof.py`. Expected and observed results pass valid 40 percent conversion, cloud, stale fill, late and missing receipt, outage and invalid uint8 checks. Validate the CMR folder with `python -B scripts/source_contracts/validate.py docs/experiments/source-snow/cmr` in the shared validator environment. The JSON Schema validates the extracted sidecar, not binary HDF. All fixtures are synthetic. A real granule, authenticated redirect trace and documented subset compatibility could change the recommendation.

The [availability review](availability.md) recommends keeping 007 for dated observation context, deferring hosted subsets and restricting 061 to historical comparisons. [Dispositions](dispositions.csv) cover every existing route. The extended proof checks two-site revision replay and recommendation integrity.
