# HRDPS route comparison

Research for #52, parent #50, handoff to #22. Checked 2026-12-21 UTC. Public documentation and synthetic records only; no provider requests, installed dependencies, spend or measured forecast skill. Recommendations remain conditional on field and decoder validation.

## Findings and routes

The simplest ad hoc baseline is anonymous Datamart GRIB2; ongoing acquisition must use AMQPS notifications, not directory polling. The [usage policy](https://eccc-msc.github.io/open-data/usage-policy/readme_en/) calls the services free, requires contact at 86,400 requests/day, warns access can be limited, and prohibits batch WMS tiles. It gives no contractual latency or reset guarantee. No registered-free, trial, paid upgrade or billing account requirement was documented in the sources checked; these are unknown alternatives, not additional supported tiers.

| Route | Shape and use | Availability and loss |
|---|---|---|
| Open Government catalogue | Dataset UUID `5b401fa0-6c29-57f0-b3d5-749f301d829d`; HTML metadata and resource links, not numeric cells | Discovery only; metadata updates are not forecast publication timestamps. No pagination needed for this one record. [Official record](https://open.canada.ca/data/dataset/5b401fa0-6c29-57f0-b3d5-749f301d829d) |
| Datamart HTTPS + AMQPS | Original GRIB2; file per variable/level/lead. Baseline for numeric inputs, conditional on decoder checks | Notifications announce availability, not complete receipt. Four cycles; no measured latency. [Datamart](https://eccc-msc.github.io/open-data/msc-datamart/readme_en/) documents dynamic date roots and about 30-day retention dependent on disk space |
| HPFX alternative | Same distribution family, not independent forecast; compare exact payload and slot before fallback | Best-effort Internet link and 30-day retention documented by the same Datamart page; no assumed byte equivalence |
| GeoMet WMS | Capabilities XML, GetMap raster dimensions width × height, styles and time dimensions | Display only; colours cannot recover raw cloud values, provenance or fill masks. Official catalogue links `HRDPS.CONTINENTAL_TT`, which proves temperature display, not low cloud/visibility layers |
| GeoMet WCS | Candidate numeric coverage with subset bounds and coverage identifier | Exact HRDPS cloud/visibility coverage identifiers, formats, nodata and preserved run metadata unverified. [GeoMet release notice](https://comm.collab.science.gc.ca/mailman3/hyperkitty/list/geomet-info%40comm.collab.science.gc.ca/thread/O2GSNCPVOEWAMTBUALTCBHH2A6TTOT7N/) reports failures for several WCS datasets. Abstain pending validation |
| Local retained GRIB and receipt manifest | Exact bytes plus complete receipt and decision records | Replay only for retained eligible versions; seven-day payload retention cannot support older full replay. No network terms apply to synthetic fixture |

All external links in this report were checked on the date above. Rendered HRDPS documentation failed through the research browser; the [official source Markdown](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_hrdps/readme_hrdps-datamart_en.md) was accessible. It documents 00/06/12/18 UTC cycles, hourly leads through 048, some WEonG fields beginning at 001, a 2540 × 1290 rotated lat/lon grid, and filename layout:

```text
YYYYMMDD/WXO-DD/model_hrdps/continental/2.5km/HH/hhh/
YYYYMMDDTHHZ_MSC_HRDPS_VAR_LVLTYPE-LVL_RLatLon0.0225_PThhhH.grib2
```

Use the actual notification path; the older `today/model_hrdps/...` examples conflict with the repository's prior dated audit of failed generic paths. Do not infer retirement of all aliases. GRIB2 edition is a format version, not model version; operational model version remains unknown here. Whole file is the chunk; pagination does not apply. Check expected length, full decode and required fields before declaring receipt; 404, timeout, partial response, decoding errors and service limits stop ingestion. Never turn them into zero.

The [official variable table](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/assets/csv/HRDPS_Variables-List_en.csv) lists TCDC as total cloud cover (%) and VISIFG/VISLFG as ice/liquid-fog visibility (m), at 2 m above ground. The filename example instead labels VISIFG `Sfc`: preserve this conflict and resolve using actual GRIB level keys before adoption. Low-cloud fraction is not verified by that table. TCDC and sky-state categories cannot substitute for low cloud. The fixture's explicitly declared 2 km visibility is a conversion test, not an assertion of native HRDPS units or general visibility semantics.

## Client selection, checked 2026-12-21

| Route/client | Maintainer, maintenance and licence | Coverage, authentication and gaps |
|---|---|---|
| AMQPS: Python MetPX-Sr3/Sarracenia v3 | [MetPX repository](https://github.com/MetPX/sarracenia), release notes and development history; GPL-2.0 as repository labels it. Exact deployment release not selected | Provider-linked data pump; retrieves files and preserves paths. Public subscription setup needs documented broker configuration; no personal account created. No package fee documented; runtime costs remain. Does not decode meteorology |
| HTTPS ad hoc | Provider documents wget for one-time retrieval | No dedicated HRDPS SDK found in provider docs, catalogue or MetPX docs. Raw ad hoc transfer remains necessary; generated client support unverified |
| Local GRIB: Python cfgrib/ecCodes | [ECMWF cfgrib](https://github.com/ecmwf/cfgrib), Apache-2.0; [changelog](https://github.com/ecmwf/cfgrib/blob/master/CHANGELOG.rst) lists 0.9.15.1 dated 2025-09-30 | Reader, not downloader. No authentication or licence fee; binary ecCodes dependency. CMC local tables and rotated-grid decoding must be tested, not inferred from generic GRIB support |
| WMS/WCS: Python OWSLib | [GeoPython repository and docs](https://github.com/geopython/OWSLib), BSD-3-Clause; active history/tests visible, exact latest release not established | `WebMapService(...).contents`, `getmap(...)`; WCS supported as a protocol. No product-specific coverage guarantee. Public endpoint, no package fee; limits still apply |
| Catalogue/local manifest | Browser for discovery; Python standard library for synthetic proof | No numeric retrieval client needed. No provider catalogue SDK established in sources searched |

Least complex ongoing candidate: Sarracenia retrieval plus a documented local reader. Untested pseudocode: `xr.open_dataset(path, engine='cfgrib', backend_kwargs={'read_keys': ['centre','tablesVersion','localTablesVersion','gridType'], 'errors':'raise'})`. Inspect `time`, `step`, `valid_time`, level, units, bitmap/missing values and grid coordinates; retain original bytes and all GRIB identification keys. Heterogeneous files may require `cfgrib.open_datasets`; never silently drop a failed field. These methods are documented in cfgrib, but HRDPS-specific compatibility, missing-value mapping and errors were not exercised. Current ECCC documentation also names wgrib2/GDAL rotated-grid support; neither proves CMC variable-table interpretation. No SDK or network call is made by the proof.

## Dry cost and rights

Planning date 2026-12-21; currency CAD for local rates, currently unknown. Define F as total compressed bytes of two desired fields for one cycle/lead covering both sites, C catalogue bytes, M map bytes, W coverage bytes, t CPU seconds per lookup, p CAD/CPU-second, e CAD/GB transfer and s CAD/GB-month storage. Sizes are unknown: no files fetched. Decoded float32 upper working arrays for two fields alone are 2 × 2540 × 1290 × 4 = 26,212,800 bytes, excluding coordinates and masks; this is not a transfer estimate.

| Route | One lookup | 30 daily lookups and seven-day retained peak | Cost/trigger |
|---|---|---|---|
| Catalogue | 1 request; C returned; server bytes unknown | 30 requests, 30C transfer, 7C storage if retained | Provider CAD 0 access; local transfer/storage unknown; no numeric result |
| GRIB/HPFX | 2 object GETs plus notification overhead; F read and returned client-side | 60 GETs plus broker traffic; 30F bytes; peak 7F | Provider CAD 0 access; local `30t*p + 30F/1e9*e + 7F/1e9*s` conservative storage-month bound; no paid overage documented, blocking possible |
| WMS | 1 layer-specific capabilities + 2 maps; XML + 2M returned; server reads unknown | 90 requests, 30(XML+2M); peak 7(XML+2M) | Display only; identical local formula replacing F; no batch tile collection |
| WCS candidate | 1 capabilities + 2 coverage requests; XML + 2W returned, server reads unknown | 90 requests, 30(XML+2W); peak 7(XML+2W) | Unsupported estimate until coverage verified; local cost unknown |
| Local archive | 0 remote requests; F local read, four site-field values returned | 30F local reads; retained 7F | Existing hardware marginal cost unmeasured; self-hosted compute/storage not free by assumption |

Thirty daily GRIB acquisitions are systematic and therefore require AMQPS; the two GETs are resulting transfers, not polling. Additional retries, revision traffic and metadata increase these estimates; stop rather than retry without bounds. No trial credits assumed. [ECCC licence source v2.1.1, August 2026](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/licence/readme_en.md) allows royalty-free commercial use, adaptation and distribution subject to attribution, third-party exclusions and non-endorsement. Retaining eligible data is permitted by those terms; provider deletion is an availability constraint. Record the applicable licence per receipt. Code licences do not license provider data.

## Mapping to #16 and recommendation

Follow the [time contract](../16-snapshot-time/README.md). All these inputs are forecasts, not observations or static terrain. Store site aliases and east-positive illustrative coordinates St. John's (-52.71,47.56), Whitbourne (-53.55,47.42); actual cell indices and coverage are unknown until decoding.

| Contract field | Native mapping and gap |
|---|---|
| provider/product/version | ECCC / HRDPS or HRDPS-WEonG; model version unknown, preserve source edition |
| grid/datum/footprint/height | GRIB grid template, pole rotation, scanning and earth-shape keys; verify transformed site cell. Vertical datum unknown; preserve level conflict noted above |
| run/member | Filename and GRIB reference time must agree; deterministic member explicitly marked, not ensemble member 0 |
| variable/units/valid | Table + GRIB parameter/category/discipline/local table identifiers, level, declared units; run plus lead and time-range keys. Instant versus interval must be checked |
| issued/published/received | Run initialization is not proven issue time. Actual issue unknown until evidenced; notification time is publication evidence candidate only. Receipt is adapter-generated after complete validation; absent timestamp stays missing/unknown |
| revision/content/checksum | Revision order unknown without evidence; retain immutable payload identity and checksum generated on receipt. Conflicting same-slot versions must be unresolved, not sorted by filename |
| flags | Bitmap/nodata preserved as null; partial/corrupt excluded; publication-unavailable flag retained |
| rights/retention | Dated licence plus chosen seven-day payload rule; metadata retention policy unresolved |
| schema/policy/snapshot/receipt_event/decision | Adapter-generated immutable IDs, version and manifests; no native equivalents. Receipt cannot be reconstructed from current catalogue |

Recommend conditional GRIB live use for individually validated fields; abstain for low cloud and general visibility until semantic gaps resolve. HPFX fallback must match run, valid time, grid, field, level, units and content; a map fallback yields unknown. Historical replay requires exact retained payload and first complete receipt before cutoff; current remote archive alone cannot establish this. Seven-day deletion prevents older payload replay. Evidence that could reverse these choices: validated HRDPS local decoder tables, confirmed low-cloud and visibility coverage contracts, receipt timing and equivalent fallback payloads. No future-night coverage or observing success percentage is claimed.

## Offline evidence

[fixture.json](fixture.json) defines a fictional already-decoded cell, not a complete #16 record. [proof.py](proof.py) tests conversion, slot identity, missing publication, late revision cutoff/equality, unknown receipt, partial file, fill/map rejection and unavailable/over-quota primary fallback. The eligible-cache fallback preserves the numeric answer; a map-only fallback stops. This deliberately does not implement an adapter or full schema validation.

Run from repository root: `python3 -B docs/experiments/source-hrdps/proof.py`. Expected and actual: `PASS: 12 synthetic checks`; failures raise and exit nonzero. CSV structure, relative links and `git diff --check` also checked. #22 receives the semantic blockers above and should seek separate authorization for real decode/coverage validation. #50 receives [routes.csv](routes.csv); leave implementation and measured skill open.
