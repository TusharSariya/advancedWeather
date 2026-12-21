# OVATION access comparison

Checked 2026-12-21 UTC for #77, parent #50 and consumer #28. Public documentation and synthetic examples only. Prefer a bounded evaluation of swpc-kit for numerical retrieval, preserving native data and receipt evidence. SDK integration and live coverage remain untested.

## Routes and meaning

The [NOAA product page](https://www.spaceweather.gov/products/aurora-30-minute-forecast) describes a 30–90 minute horizon depending on solar-wind travel, with northern and southern displays. The rendered map is the simplest anonymous viewing baseline. It cannot supply a calibrated probability for a particular observer, weather, equipment or travel window.

The inventory identifies the numerical endpoint at `https://services.swpc.noaa.gov/json/ovation_aurora_latest.json`. Expected envelope has Observation Time, Forecast Time, Data Format and coordinates of longitude, latitude and intensity. Verify these names and semantics against a permitted future sample before ingestion. Coordinate normalization must preserve original longitude and grid ordering. This research makes no request to that endpoint. Map pixels and numerical grid are related outputs from one model.

| Route | Shape and use | Limits |
|---|---|---|
| Latest numerical JSON | One global grid, no pagination established | Overwrites latest, publication and revision evidence uncertain |
| Rendered maps | North/south images with legend and time | Display only, no numerical fallback |
| Historical records | Retained permitted snapshots | No complete official issue-time archive verified |
| Local fixture | Synthetic normalized JSON | Offline policy evidence only |

The [2020 NOAA upgrade notice](https://www.weather.gov/media/notification/pdf2/scn20-98ovation_2020.pdf) documents version 2.0. This does not establish current payload version. Native dtype, cadence guarantee, grid dimensions, update latency and error payloads remain unverified. Missing timestamps, partial rows and nonfinite values require rejection. Preserve fallback mode as unknown if the payload lacks it. A forecast target is an instant, not guaranteed validity throughout the preceding hour.

## SDK choices

The [swpc-kit repository](https://github.com/Tabrigos/swpc-kit), checked 2026-12-21, identifies a Python community client maintained by Tabrigos under MIT. It labels itself beta, mentions first PyPI release 0.3.0, and exposes tests and a changelog. Python 3.12+ and optional client dependencies apply. It documents `Client.ovation_aurora()` and `parse_ovation_aurora`. Conditional requests and age/error checks are described. Its API and metadata fidelity require integration testing before adoption. Retain receipt and raw headers outside its parsed object.

[OvationPyme](https://github.com/lkilcommons/OvationPyme) implements the model in Python. It does not establish parity with the operational service or provide an interchangeable forecast archive. Exact release, licence and current maintenance were not verified, so self-hosted inference is deferred. Provider product documentation disclosed no official retrieval SDK. The bounded search checked NOAA documentation and the two repositories. No generated client contract was verified. Images need a browser, and Python json is sufficient for local fixtures.

Future documented trace, not executed, is Client with the client extra, then ovation_aurora, then validation of target/source times and complete grid. Handle RateLimited by stopping until a later run, preserve compatible cached data only while its target remains usable, and abstain on stale or unknown modes. Prefer this client over raw HTTP if its metadata survives. A local parse example would pass saved bytes to parse_ovation_aurora and compare native timestamps and every coordinate with the decoded model. No package installation occurred.

## Dry workload and rights

One global JSON lookup costs one request, B transferred bytes and O(number of grid rows) parsing work. Thirty daily lookups cost 30 requests and 30B transfer, with at most 7B payload retention before metadata overhead. Two site queries can share the same grid. B is unknown without a permitted sample. Map use adds one image request per selected hemisphere, using its own unknown size M. Historical files use one local read each, with no new provider transfer. Self-hosted inference adds unknown solar-wind retrieval and compute.

No documented paid tier, free credit, registration requirement or billing account was established for the anonymous public product. No dollar charge is claimed merely because it is public. Provider quotas, commercial reuse, retention rights and redistribution conditions remain unverified. Client MIT terms do not establish payload rights. Budget estimates are formulas checked 2026-12-21, with host USD rates unknown and no spend. Stop on rate limits, missing terms or unknown billable operations. A daily workload is a cost comparison, not adequate operational refresh for this horizon.

## Mapping and proof

Map Observation Time to source-input time, Forecast Time to valid instant and complete retrieval to adapter-generated received time. Provider, product, grid, units, original coordinate convention and content identity accompany the record. Publication, issue and revision ordering remain unknown unless independently evidenced. No ensemble member is assumed. The current forecast-only #16 schema needs an explicit source-observation time and mode contract. Do not infer publication from the HTTP date.

[fixture.json](fixture.json) uses invented normalized timestamps and points. [proof.py](proof.py) tests a 60-minute forecast, 30-minute setup with 30 minutes remaining, 130-minute setup with expiration, unknown timestamps, late corrections, longitude wrap and unavailable or over-quota fallback. It rejects rendered output. Run `python3 -B docs/experiments/source-ovation/proof.py` from root. Expected and actual result is PASS. Tests use normalized data and do not validate a provider parser.

#28 should confirm actual native metadata, SDK behavior, mode semantics and rights before adoption. Historical replay requires retained receipts, and unavailable evidence must remain visible.

## Native service contract

The [SWPC service folder](swpc/README.md) provides OpenAPI 3.1.0, method/status-bound examples and opt-in SDK recipes. It covers numerical file access. Map, archive and local routes retain their documented limitations. Synthetic examples do not verify native grid completeness, error bodies or SDK behavior.

## Availability extension

Keep OVATION for near-term context and abstain for a two-hour forecast. The [availability review](availability.md) separates five-minute cadence, variable forecast lead and remaining time at setup. [Route dispositions](dispositions.csv) and [offline checks](availability_check.py) cover all existing routes without claiming live validation.
