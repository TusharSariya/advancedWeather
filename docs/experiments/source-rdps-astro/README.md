# RDPS astronomy access comparison

Checked 2026-12-21 UTC for #62, parent #50 and consumer #30. Public documentation and synthetic tests only. No provider data requests, dependency installation or spending.

## Recommendation and route evidence

Use the public astronomy page for manual context. Numerical adoption remains conditional on verified current payloads and parameter definitions. The earlier repository audit found a stale experimental listing. This investigation does not recheck that listing. A recent page timestamp cannot establish a fresh forecast.

The [provider GRIB2 guide](https://eccc-msc.github.io/open-data/msc-data/nwp_rdps/readme_astro-rdps-datamart-alpha_en/) documents seeing and transparency, a 35 km polar stereographic grid, hourly leads through 84 hours and cycles 00/06/12/18 UTC. HTTPS directory listings and AMQP notifications identify files under `model_gem_regional/astronomy/grib2/{HH}`. Its retention claim is 24 hours. This is a testing feed. Exact field codes, numeric types, missing-value encodings, current filenames and delivery latency require verification.

The [astronomy page](https://www.weather.gc.ca/astro/index_e.html) describes three-hourly seeing displays and hourly transparency through 84 hours. Preserve displayed cycle, valid time and legend. An image may lose numerical precision and source metadata. No machine-readable replacement for the experimental feed was verified. A map must not silently become an arcsecond measurement. No independent mirror or paid numeric astronomy tier was established.

## SDK comparison

| Route | Client evidence checked on the audit date | Limits and choice |
|---|---|---|
| AMQP acquisition | [MetPX Sarracenia v3](https://github.com/MetPX/sarracenia), Python, MetPX maintainers, GPL-2.0, repository has release notes, tests and v3 documentation | Candidate retrieval client. Broker configuration and current astronomy topic remain unverified. Software has no purchase charge, hosting costs remain |
| GRIB files | [ECMWF cfgrib](https://github.com/ecmwf/cfgrib), Python, Apache-2.0, documented Beta package with changelog and ecCodes dependency | Local decoder. Prefer documented reader over custom binary parsing. ECCC astronomy parameter support must be tested |
| Web display | Provider browser interface | Manual only. No packaged astronomy API SDK verified |
| Saved fixture | Python standard library JSON | Local synthetic reader, no network |

Provider product documentation and the two client repositories were reviewed. No dedicated maintained RDPS astronomy SDK, generated schema or community product-specific client was verified. Latest package releases and compatible ECCC definition tables remain open. Sarracenia transports files and cfgrib interprets them. Neither supplies missing astronomical semantics.

For a later authorized integration, configure Sarracenia to receive only the verified astronomy topic, wait for complete delivery, then call documented `cfgrib.open_datasets(local_path, backend_kwargs={'indexpath': ''})`. Inspect each returned dataset for parameter identity, reference time, step, coordinates, units and masks before selecting a site. Keep message metadata and original bytes alongside parsed fields. A decode exception, unknown parameter, partial file or missing expected lead causes abstention. This pseudocode is unexecuted and provides no guarantee of SDK field parity. Anonymous file access is documented. Broker credentials and access policy must be checked before subscription.

## Costs, rights and dry workload

One lookup means one cycle and requested target for both example sites and both fields. Let B be the compressed bytes per complete field file, H directory bytes and M decoded memory. For an HTTPS discovery and two files, requests are 3, transfer H+2B and compute two decodes costing C. Thirty daily lookups require 90 requests, 30H+60B transfer and 60 decodes. Seven-day retention is 14B plus metadata. AMQP removes repeated discovery but adds unknown notification bytes and persistent connection resources. File count is an assumption to verify, not a measured layout.

A manual page lookup costs one page plus K assets, with transfer P+sum(asset bytes). Thirty repetitions multiply requests and transfer by 30. Seven retained snapshots cost seven times their size. Numeric reuse is unsupported until legend and rights are verified.

No documented API purchase price was found in these sources. Public access does not bound client bandwidth, storage or compute. In CAD at the audit date, client cost is request_count×request_rate + transfer×egress_rate + retained_bytes×storage_rate + decode_time×compute_rate. Rates, quotas, reset periods and overage terms are unknown. No verified trial, paid tier or registration allowance can be compared. Obtain applicable dataset retention and redistribution terms before retaining real payloads. Synthetic fixtures have no provider retention obligation.

## Mapping to #16

| Native evidence | Proposed mapping and uncertainty |
|---|---|
| RDPS cycle | run and issue candidate, confirm definition |
| Lead and payload validity | valid UTC, preserve original time scale |
| Header/page update | supplementary evidence only, publication unknown unless documented |
| Completed transfer | adapter-generated receipt UTC |
| Parameter and legend | variable, units and version, separate seeing and transparency |
| Grid and projection | grid reference and site conversion, datum unresolved |
| Deterministic field | deterministic member |
| Replaced file | content identity plus retained receipt, revision order unknown |
| Rights and quality | preserve evidence and unknowns, masks never zero |

#16 cannot infer publication or revision from a directory date. A current page around an old payload is excluded by the proposed freshness policy. The synthetic six-hour maximum cycle age below is a test choice requiring #30 review. Historical replay needs original received versions. A verified cache matching field, legend, cycle and target can serve as fallback. Otherwise abstain.

## Offline verification

Run `python3 -B docs/experiments/source-rdps-astro/proof.py`. [Fixture](fixture.json) uses invented categories and times. Checks preserve separate seeing/transparency, legend, unknown receipt, late revision, stale payload despite a fresh page and unavailable/over-quota fallback. Expected and observed result is PASS. CSV shape, local links and diff whitespace were checked.

#30 should verify actual payload freshness, complete metadata, units, SDK decoding, archive availability and rights. No forecast accuracy or live coverage was established.
