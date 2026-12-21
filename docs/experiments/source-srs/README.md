# SRS optical archive research

Checked 2026-12-21 for #82 and parent #50. Handoff to #29 and #39. Recommend PyAuroraX for instrument discovery, archival downloads and calibration handling. [Core contract](core/README.md), [routes](routes.csv), [fixture](fixture.json) and [proof](proof.py) supply documentation and synthetic evidence. No frame, calibration payload or live SDK call was collected.

The [provider software page](https://data.phys.ucalgary.ca/tools/software/) recommends Python PyAuroraX and IDL-AuroraX for optical instruments. [PyAuroraX reference](https://aurorax.space/docs/developer/pyaurorax) documents the PyAuroraX object and data submodule. The [release announcement](https://data.phys.ucalgary.ca/news/posts/2024-06-21-pyaurorax-idlaurorax-v1.html) establishes provider maintenance and optical archive support. The follow-up below records package evidence. Installed runtime compatibility remains untested. Standard file readers alone do not select the right calibration.

| Route | Recommendation | Limit |
|---|---|---|
| Original archive | PyAuroraX data.ucalgary download/read workflow | Verify instrument-specific dataset and native image metadata |
| Skymap/calibration | Provider download_best_skymap workflow | Match camera, channel and validity interval before use |
| Latest preview | Core stream endpoint or provider viewer | Mutable display cannot establish historical receipt or scientific intensity |
| Local retained original | Preserve original file and calibration together | Rights and complete lineage still required |

The [skymap description](https://data.phys.ucalgary.ca/sort_by_project/other/documentation/skymap_file_description.pdf) is a primary layout reference, but its full text was inaccessible during this audit. Exact native arrays, dimensions, units, missing-value codes, projection and field names remain gaps. The 2×2 fixture is an invented decoded sidecar. It is neither a captured file nor a claim about a camera's resolution. Preserve exposure start/end, camera, channel, pixel values, calibration identity and validity. No assumed local station coverage is established for either Newfoundland site. A missing image gives unknown visibility.

For #16, exposure is observation validity, camera/dataset identifies the source, calibration release identifies static context, and receipt is adapter-generated UTC. Publication and first availability are unknown unless evidenced independently. Member is inapplicable. Preview update time cannot replace exposure or local receipt. A retained calibration must cover the full exposure and the same device/channel. An unavailable or over-quota source uses a previously eligible original with matching calibration or abstains. No observation may enter a decision made before its receipt.

Dry costs use M listing bytes, F frame bytes and C calibration bytes per lookup. One lookup needs at least one listing and two file reads, returning M+F+C bytes. Thirty daily lookups cost at most 30(M+F+C) transfer bytes before cache reuse, with at least 90 requests. Seven-day retention is 7(F+C) plus metadata. Server read amplification, local decode CPU, compression and request pagination are unmeasured. The later availability review confirms anonymous free downloads. Quota/reset, overage policy and local storage/egress rates remain unknown. Verify instrument-specific data policy, citation and redistribution permission before retention. No trial or paid equivalent was verified.

Run `python3 -B docs/experiments/source-srs/proof.py`. Expected and observed checks pass camera/channel preservation, exposure ordering, season mismatch, unknown/late receipt and unavailable-source abstention. The shared validator checks the Core examples. Real binary readers, skymap selection, SDK return fidelity, archive completeness, availability lag and measured skill remain unverified.

The [availability review](availability.md) and [route dispositions](dispositions.csv) extend this audit. Keep historical observations and calibration research, use retained originals as fallback and reject mutable previews for quantitative replay. Current primary documentation confirms free anonymous downloads while restricting redistribution and commercial use. Local live coverage remains unverified.

## SDK and cost follow-up, 2026-12-21

The following documentary comparison resolves the review gaps. Provider [software guidance](https://data.phys.ucalgary.ca/tools/software/) was rechecked, along with repository and registry evidence. The [provider bulletin](https://data.phys.ucalgary.ca/) dated 2026-12-16 announces PyAuroraX 1.28.0 and IDL-AuroraX 1.13.0. The registry search snapshot still showed Python 1.27.0 from 2026-10-14. Use the bulletin as maintenance evidence, while verifying an exact installation version before adoption.

| Client and language | Maintainer, licence and maintenance evidence | Authentication and costs | Route coverage and choice |
|---|---|---|---|
| [PyAuroraX](https://github.com/aurorax-space/pyaurorax), Python | University of Calgary AuroraX, Darren Chaddock. [Registry](https://pypi.org/project/pyaurorax/) records Apache-2.0. Provider release evidence above | Public archive download needs no account. Optional API key in the general constructor does not imply archive authentication. No package fee, local compute/storage apply | Preferred archive and matching calibration download/read workflow. CLI is limited to Search Engine functions. Native parity untested |
| [IDL-AuroraX](https://github.com/aurorax-space/idl-aurorax), IDL | University of Calgary. [Apache-2.0 licence](https://raw.githubusercontent.com/aurorax-space/idl-aurorax/main/LICENSE). Provider release evidence above | Same anonymous archive access. Library is open source, IDL runtime entitlement and monetary cost require separate verification | Named retrieval and reader trace below. Suitable for existing licensed IDL installations, unnecessary runtime dependency for this Python experiment |
| Standard HTTP plus selected Core OpenAPI, language independent | Provider selected API 1.91.1 retained in [Core](core/README.md). No generated SDK was identified on the provider software page or in the AuroraX repository overview | Anonymous selected listings/preview. No observed fee. Numeric quotas and reset unknown | Listing and preview fallback only. No native optical decoding or automatic calibration matching. Generated-client maintenance and licence unknown because no candidate established |
| [SciPy readsav](https://docs.scipy.org/doc/scipy/reference/generated/scipy.io.readsav.html), Python | SciPy community, current reference renders 1.18.0. Package licence/version should be checked before adoption | Local reader, authentication and requests inapplicable. Local CPU and temporary decompression storage | Generic calibration IDL-save decoder candidate. Returns variables, does not establish scientific field names or select a matching camera. Prefer provider reader |

Alternative search checked provider software and documentation pages, AuroraX repositories, PyPI and searches for optical download/skymap clients. The provider workshop overview mentions SPEDAS for THEMIS/REGO, but no verified equivalent covering all selected routes emerged. Its detailed licence, authentication, release and calibration parity remain unverified, so it is deferred. HAPI clients target time series and are not established optical image readers. This bounded negative result does not establish that no community client exists.

The [IDL data reference](https://docs.aurorax.space/code/idlaurorax_api_reference/data/) documents this retrieval-to-reader trace. It is pseudocode only, with no SDK execution in this audit.

```idl
files = aurorax_ucalgary_download('THEMIS_ASI_RAW', $
  '2027-01-09T23:50:00', '2027-01-09T23:51:00', site_uid='gill')
frames = aurorax_ucalgary_read(files.dataset, files.filenames)
```

The reader accepts local filenames and the returned dataset structure. Preserve metadata by leaving `no_metadata` unset. Its optional start/end arguments filter decoded records. The documented `aurorax_ucalgary_download_best_skymap` selects calibration by dataset, station and time, but the caller must still verify camera, channel and full exposure coverage. `gill` is an example station, with no inferred Newfoundland coverage. No native field spelling is invented here. Missing exposure or identity from the returned structure requires abstention until the binary mapping is verified.

On download failure, empty filenames, partial listing or reader failure, record a failed acquisition and do not assign receipt to an incomplete file. A matching eligible retained original may be selected, otherwise return unknown. Exact SDK exception classes and automatic retry behavior remain unverified. The [offline recipe](core/recipes.py) preserves all listing metadata and rejects inconsistent counts. The [proof](proof.py) exercises wrong calibration, missing frame and late receipts independently. Neither demonstrates binary fidelity. A generic `readsav` result supplies lowercase variable names and arrays, whose native units and identity must be validated before creating the synthetic sidecar shape.

| Route, one lookup per day | Requests and bytes per lookup | 30 daily lookups and seven-day retained bytes | Charges and limits as of 2026-12-21 |
|---|---|---|---|
| Archive | q listing pages plus one frame/file GET. Metadata M, delivered file F. Provider bytes read unknown | 30(q+1) requests, 30(M+F) returned bytes, 7F + metadata retained | Anonymous download fee zero, no billing account documented. Network access/egress and local storage rates depend on user resources |
| Calibration | q_c listings plus one calibration GET, M_c+C returned | 30(q_c+1), 30(M_c+C) without reuse, 7C + metadata. Reuse only identical valid calibration | Same download terms. Unknown quota/reset and throttling, no priced overage tier established |
| Preview | d discovery requests plus one latest GET, D+P returned | 30(d+1), 30(D+P), illustrative 7P if retention permitted | No download fee. Repeated latest images cannot reconstruct historical exposure. Redistribution restricted |
| Synthetic cache | Zero provider requests, zero network bytes. Read local F_s+C_s | 30 pairs of local reads, retain 7(F_s+C_s) if daily distinct copies needed | Network, quota, billing and currency inapplicable. CPU/storage platform costs unknown |

q, q_c and d include unmeasured discovery/pagination overhead. F/C/P are compressed delivery sizes, not decoded array size. Bytes read at the provider and wire overhead are unknown for every external route. CPU is 30 times measured per-lookup decode time once measured, with extra temporary space for decompression. Local storage cost is retained GB multiplied by the chosen GB-month tariff. Transfer cost is returned GB multiplied by the applicable network tariff. Numeric tariffs, currency, quota scope/reset and overage triggers are unknown, so no total money estimate is asserted. No paid, trial or registered-only tier was established. Software licences do not grant image redistribution. The existing data-policy restrictions and instrument-specific attribution still apply to actual retained originals.

Verification observed on 2026-12-21. Both offline proof groups passed, selected OpenAPI validation passed all five operation-bound examples, relative Markdown links resolved, CSV row widths matched and `git diff --check` passed. No native data or SDK execution occurred.
