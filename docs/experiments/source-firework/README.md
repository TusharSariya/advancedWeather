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

| Client | Maintenance and licence evidence | Scope |
|---|---|---|
| Python MetPX Sarracenia | [Repository](https://github.com/MetPX/sarracenia), checked today, has ongoing issues and PRs. Exact release and licence must be verified before adoption. | Provider-linked retrieval framework. Broker configuration and authentication need documented validation. Preserves file delivery, does not decode particulate fields. |
| Python cfgrib/ecCodes | [ECMWF repository](https://github.com/ecmwf/cfgrib), checked today, documents xarray integration and GRIB mapping. Exact pinned version, licence and CMC table compatibility remain unresolved. | Local decoder, no retrieval. |
| GDAL or wgrib2 | GRIB specification explicitly links support for rotated grids. | Alternative decoder candidates. FireWork parameter semantics and licence/version compatibility still need validation. |
| Display | No verified FireWork-specific SDK found in the product and delivery documentation searched. | No automatic numeric fallback. Generated clients and community product clients remain unverified. |

No verified maintained product wrapper provides end-to-end FireWork semantics. Use the delivery framework and format reader before considering custom HTTP. Untested trace for a later authorized integration is Sarracenia filtered subscription → complete local file → xarray.open_dataset(path, engine="cfgrib") → inspect parameter/table, level, units, stepType, start/end step and bitmap → select site cell. Preserve rotated-grid transformation and requested versus selected coordinates. Decoding failure stops the field. This is pseudocode, not SDK verification.

## Dry budget and rights

One lookup means one field/lead covering both example points. Let B be compressed file bytes, D discovery requests and M decoded memory. File retrieval needs D+1 requests and B transferred, returning two numeric values. Thirty daily lookups cost 30(D+1) requests, 30B transfer and at most 7B retained native payload plus manifests. Four-byte grid values alone occupy 729×599×4 = 1,746,684 bytes per field, excluding overhead. Compression and message counts remain unknown. AMQP adds broker traffic and potentially unwanted files unless filters are tested. A map needs its own bytes and requests and has no equivalent numerical output.

As of this check no provider charge, free allowance, quota reset or paid tier was established from the accessible specification. Public documentation does not establish a free production entitlement. Client compute, network and storage costs are environment-dependent. Estimate USD as 30B times transfer rate plus 7B times storage rate and decode time times compute rate, with rates explicitly unknown. No billing account or trial credit assumed. Cost-recovered services are linked by the documentation but scope and prices were not investigated. Storage and redistribution permissions require a verified applicable licence before real payload retention or publication. Synthetic files have no network terms.

## Field mapping and proof

Map provider/product and deterministic run separately from member ensembles. Filename initialization is run time, never actual publication or first receipt. Lead plus run gives valid instant only after checking the GRIB statistical interval. Record parameter/table version, variable, unit, grid/CRS, level, averaging period, missing code and quality. First complete receipt and checksum are adapter-generated. Unknown issue/publication/revision remains explicit. A digest identifies bytes without proving provider revision order. #16 needs a stated policy for absent issue time and evidenced revision ordering. Historical fallback requires an unchanged compatible snapshot available before the cutoff.

[Fixture](fixture.json) uses invented surface PM2.5 of 12 µg/m³, an explicitly synthetic one-hour mean, cutoff Jan 10 00:00 UTC and target 02:00 UTC. Coordinates, when requested, are east-positive St. John's (−52.71,47.56) and Whitbourne (−53.55,47.42). No native averaging claim follows from the fixture.

Run `python3 -B docs/experiments/source-firework/proof.py`. Expected and actual PASS covers height/statistic preservation, display rejection, optical-depth rejection, missing timestamp, late revision and unavailable/over-quota fallback. CSV and relative links checked. #23/#27 must verify actual field encodings, licence, SDK behavior and column versus surface relevance before use. No observed forecast skill was tested.

## Legacy interface package for historical use

The [Datamart folder](datamart/README.md) contains the standalone file-operation OpenAPI contract, matched examples, native sidecar schema and SDK recipes. AMQP delivery remains a documented messaging candidate with unverified native message shape. Display routes remain a numerical API gap. Existing synthetic replay checks are preserved.
