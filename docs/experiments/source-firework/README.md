# FireWork interface comparison

Checked 2026-12-21 UTC for #65, parent #50 and consumers #23/#27. Documentation and synthetic tests only. No data retrieval, dependencies or spending.

**Current recommendation is historical-only research for standalone FireWork, which merged into RAQDPS in June 2024.** See the [availability review](availability.md) and [route dispositions](dispositions.csv). The earlier recommendation below is retained as audit history and is superseded for live use.

Earlier recommendation, now superseded, was to prefer Sarracenia for ongoing delivery and a validated GRIB decoder for numeric fields. A cached matching field with receipt evidence can support replay. A smoke map cannot replace surface concentration or column extinction. Adoption depends on validating the exact parameter, level and temporal statistic.

## Routes and evidence

The [official GRIB specification](https://eccc-msc.github.io/open-data/msc-data/nwp_raqdps-fw/readme_raqdps-fw-datamart_en/) documents 00/12 UTC runs, hourly leads through 72 h, a rotated 729×599 grid and 24 days of retention. It links AMQP notifications and supports direct files. These documented properties require current payload validation.

| Route | Contract and limits |
|---|---|
| HTTPS files | Anonymous numerical baseline. Directory model_raqdps-fw/10km/grib2/{HH}/{hhh}. Filename carries date/run, variable, level, grid and lead. GRIB messages carry parameter tables, level, units, time statistic and missing bitmap. Native parameter identifiers and averaging periods remain unverified. |
| AMQP delivery | Notification identifies available files. Complete download and decode are required before recording receipt. Broker notification alone cannot establish availability of every requested field. |
| Smoke display / GeoMet candidate | The [product overview](https://eccc-msc.github.io/open-data/msc-data/nwp_raqdps-fw/readme_raqdps-fw_en/) could not be retrieved in this check. Current layers, numerical query support, units and archive are unverified. Treat images as display only. |
| Saved local field | Preserve native bytes, decoder version, receipt and quality evidence. Current directory retention does not prove historical operational availability. |

Each request must identify the exact forecast cycle, lead and variable. Missing file, incomplete GRIB, unknown parameter table, absent level or fill value yields unknown. No cursor assumed for direct files. Discovery overhead, latency, rate limits and delivery completeness are unknown. PM2.5 total and a difference from RAQDPS require separate identities.

## SDK evidence and recommendation

The initial SDK review left package evidence unresolved. This follow-up, checked 2026-12-21 UTC, supplies the comparison below. Software licences describe the clients. Dataset retention rights remain a separate question.

| Package and language / maintainer | Primary documentation and maintenance evidence | Licence, authentication and cost | Route coverage and decision |
|---|---|---|---|
| `metpx-sr3`, Python / Shared Services Canada MetPX | [Repository](https://github.com/MetPX/sarracenia), [registry](https://pypi.org/project/metpx-sr3/) reports a release on 2026-08-21. [Credential manual](https://metpx.github.io/sarracenia/Reference/sr3_credentials.7.html) is dated 2026-07-03, version 3.03.00rc1. These are separately observed package and manual editions. | GPLv2. Broker credentials use the documented credential file. Manual gives an anonymous ECCC default, whose present connectivity was not tested. No client licence fee identified. Host compute, transfer and storage remain budget inputs. | AMQP notification and file transfer. Candidate for a separately validated successor feed. Historical standalone FireWork subscription availability remains unverified. No GRIB semantic decoder. |
| `cfgrib`, Python / ECMWF | [Repository and reader documentation](https://github.com/ecmwf/cfgrib), [registry](https://pypi.org/project/cfgrib/) reports release 2025-09-30 and ECMWF maintainer. | Apache-2.0. Local file needs no service authentication or service quota. No client licence fee. Local decode and storage cost depends on host. | Retained HTTPS/AMQP GRIB files. Preferred numerical reader through xarray, conditional on actual CMC table and interval validation. |
| ecCodes, C with Python/Fortran interfaces / ECMWF | [Primary documentation](https://confluence.ecmwf.int/display/ECC/ecCodes+Home) identifies maintained interfaces and current release news. [Repository](https://github.com/ecmwf/eccodes) supplies version and licence source. Exact deployed version remains unselected. | Apache-2.0 per the linked ecCodes repository. Local authentication and network charges inapplicable. Host compute applies. | cfgrib dependency or direct key/value GRIB inspection. Does not supply receipt provenance or product-specific quality validation. |
| GDAL, C++ and Python bindings / OSGeo | [Documentation](https://gdal.org/en/stable/about.html) identifies OSGeo, MIT-style licence and December 2026 3.13.4 release. [Repository](https://github.com/OSGeo/gdal). | MIT-style. Local reader requires no credentials or service billing. Host costs apply. | Alternative raster reader. Exact FireWork metadata preservation remains untested, so it does not replace the guarded cfgrib path. |
| wgrib2, C utility / NOAA EMC | [NOAA documentation](https://www.cpc.ncep.noaa.gov/products/wesley/wgrib2/) and [maintained repository](https://github.com/NOAA-EMC/wgrib2) inspected. Exact adopted release and build dependency licences remain unverified. | Distribution/build licence review outstanding. No remote authentication for local decoding. No service charge identified, host costs apply. | Alternative GRIB inventory tool, deferred until build and metadata checks are complete. |
| Local synthetic sidecar reader, Python / this repository | [Recipe](datamart/recipes.py) and [synthetic schema](datamart/native-schema.json), verified by this audit's offline proof. | No external service, authentication, quotas or network costs. Repository code terms apply. | Tests the proposed contract only. Cannot decode real GRIB bytes. |

The older [`metpx-sarracenia` registry entry](https://pypi.org/project/metpx-sarracenia/) reports version 2.26.10 dated 2026-10-28. It is a different package line from `metpx-sr3`. A later date on that package does not establish compatibility with the sr3 configuration manual.

### Search evidence and remaining gaps

On 2026-12-21 the audit inspected the linked ECCC file specification, MetPX repository/manual, cfgrib documentation and the NOAA/GDAL format tools above. Web searches used the exact queries `FireWork RAQDPS Python SDK client GitHub` and `FireWork RAQDPS OpenAPI generated client ECCC`. Returned client matches included the unrelated [Fireworks AI SDK](https://github.com/fw-ai-external/python-sdk), excluded because it serves language models. The remaining matches concerned atmospheric modelling publications. No ECCC FireWork-specific community wrapper or provider-generated OpenAPI SDK was identified in those results. This is a bounded negative search, with incomplete search-index coverage. The local [OpenAPI contract](datamart/openapi.json) is our documented file interface, with no claim of provider generation or a verified generated client.

Display layers still have no verified numerical client or schema. A generic WMS client cannot establish PM concentration from a rendered map. Abstain from that substitution. For retained historical numeric data, the least complex candidate is the existing local cfgrib recipe. Future acquisition should evaluate Sarracenia against the successor product independently.

The documented, unexecuted acquisition trace is a filtered Sarracenia subscription followed by a complete local file, then `xarray.open_dataset(path, engine="cfgrib")`. Inspect parameter/table, level, units, stepType, start/end step and bitmap before selecting cells. Preserve rotated-grid transformation and requested versus selected coordinates. The [guarded recipe](datamart/recipes.py) stops on decoding or required metadata failure. The tested sidecar retains run, level, units and statistical uncertainty. Actual receipt is recorded only after complete acquisition, independently of notification time. No client can reconstruct an unrecorded historical receipt. Native decode compatibility and acquisition errors remain untested, while the synthetic proof exercises unavailable/quota fallback and cutoff rejection.

## Dry budget and rights

One lookup means one field/lead covering both example points. Let B be compressed file bytes, D discovery requests and M decoded memory. File retrieval needs D+1 requests and B transferred, returning two numeric values. Thirty daily lookups cost 30(D+1) requests, 30B transfer and at most 7B retained native payload plus manifests. Four-byte grid values alone occupy 729×599×4 = 1,746,684 bytes per field, excluding overhead. Compression and message counts remain unknown. AMQP adds broker traffic and potentially unwanted files unless filters are tested. A map needs its own bytes and requests and has no equivalent numerical output.

As of this check no provider charge, free allowance, quota reset or paid tier was established from the accessible specification. Public documentation does not establish a free production entitlement. Client compute, network and storage costs are environment-dependent. Estimate USD as 30B times transfer rate plus 7B times storage rate and decode time times compute rate, with rates explicitly unknown. No billing account or trial credit assumed. Cost-recovered services are linked by the documentation but scope and prices were not investigated. Storage and redistribution permissions require a verified applicable licence before real payload retention or publication. Synthetic files have no network terms.

## Field mapping and proof

Map provider/product and deterministic run separately from member ensembles. Filename initialization is run time, never actual publication or first receipt. Lead plus run gives valid instant only after checking the GRIB statistical interval. Record parameter/table version, variable, unit, grid/CRS, level, averaging period, missing code and quality. First complete receipt and checksum are adapter-generated. Unknown issue/publication/revision remains explicit. A digest identifies bytes without proving provider revision order. #16 needs a stated policy for absent issue time and evidenced revision ordering. Historical fallback requires an unchanged compatible snapshot available before the cutoff.

[Fixture](fixture.json) uses invented surface PM2.5 of 12 µg/m³, an explicitly synthetic one-hour mean, cutoff Jan 10 00:00 UTC and target 02:00 UTC. Coordinates, when requested, are east-positive St. John's (−52.71,47.56) and Whitbourne (−53.55,47.42). No native averaging claim follows from the fixture.

Run `python3 -B docs/experiments/source-firework/proof.py`. Expected and actual PASS covers height/statistic preservation, display rejection, optical-depth rejection, missing timestamp, late revision and unavailable/over-quota fallback. CSV and relative links checked. #23/#27 must verify actual field encodings, licence, SDK behavior and column versus surface relevance before use. No observed forecast skill was tested.

## Legacy interface package for historical use

The [Datamart folder](datamart/README.md) contains the standalone file-operation OpenAPI contract, matched examples, native sidecar schema and SDK recipes. AMQP delivery remains a documented messaging candidate with unverified native message shape. Display routes remain a numerical API gap. Existing synthetic replay checks are preserved.

SDK follow-up verification on 2026-12-21 passed all three offline proof groups, relative links, CSV widths and `git diff --check`. The optional shared JSON Schema validator could not run because `jsonschema` is absent from both available tested interpreters. No dependency was installed. Native contract files were unchanged.
