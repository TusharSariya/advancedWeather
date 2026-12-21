# Aviation reports and clients

Research for #57, parent #50, handoff to #17 and #23. Checked 2026-12-21 UTC. Evidence is public documentation and synthetic examples. No data requests, SDK installation or forecast skill evaluation occurred.

Prefer a station query through AVWX after verifying its actual upstream and preserved metadata. Keep the raw report and retrieval evidence. Cache downloads suit broad collections. For replay use a retained compatible snapshot received before cutoff, otherwise abstain. CYYT reports describe airport conditions and cannot establish Jupiter visibility at Whitbourne.

## Interfaces

[AWC documentation](https://aviationweather.gov/data/api/) describes worldwide METAR observations and TAF forecasts, structured and raw formats, 30-day access, a 100-request/minute limit, generally 400 results per query and minute-refresh compressed caches. Treat the cap as possible truncation. Split bounded windows and verify completeness. There is no verified cursor contract. A 204 means missing data, 429 throttling, and a 5xx failure requires bounded retry or abstention.

| Candidate | Request or layout | Fidelity |
|---|---|---|
| Station query | Documented example path uses /api/site/metar with ids=CYYT and format=json. TAF operation must be confirmed from the schema | Structured records and raw text available |
| Bulk current reports | /data/cache/metars.cache.csv.gz or metars.cache.xml.gz and tafs.cache.xml.gz | Full current datasets, filter CYYT locally |
| Saved reports | Original raw text plus versioned metadata manifest | Historical possession must be evidenced |

The [official OpenAPI schema](https://aviationweather.gov/data/schema/openapi.yaml) was subsequently retrieved through a documentation download. The [reports contract](reports/README.md) includes the exact selected native JSON operations. Deployed path parity remains unverified. Expected semantic shape is a station identifier, report text, observation or issue time, weather values and cloud layers, with TAF forecast groups and validity intervals. Preserve nulls and qualifiers. A raw monthless report needs explicit date context. METAR corrections and TAF amendments need independent identities. Issue frequency varies and cache refresh frequency does not prove report freshness.

## SDK comparison

| Client | Evidence and route | Decision |
|---|---|---|
| Python avwx-engine, AVWX maintainers | [Documentation](https://engine.avwx.rest/avwx.html), [repository](https://github.com/avwx-rest/avwx-engine), MIT licence. Retrieves and parses METAR/TAF | Preferred integration candidate for station reports |
| Provider SDK or generated OpenAPI client | Provider documentation links a schema, no packaged official SDK verified | Revisit after schema retrieval and field comparison |
| Python gzip, csv, ElementTree | Standard library local file readers, PSF licence | Decode downloaded cache only, no product retrieval client verified |

[PyPI](https://pypi.org/project/avwx-engine/) records a November 29, 2026 release and Python 3.10+ requirement. It warns that parsing timestamps uses current-date context. Pin a verified version before integration and supply historical context explicitly. Current docs, repository and package registry were searched. No documented cache retrieval SDK was established. Generic HTTP transport may eventually be needed for caches, subject to the missing contract.

Documented pseudocode, unexecuted:

```python
import avwx
report = avwx.Metar("CYYT")
report.update()
raw = report.raw
parsed = report.data
forecast = avwx.Taf("CYYT")
forecast.update()
```

Verify actual service selection, timeout/429 propagation, raw retention, visibility comparator and amendment fields before adopting. AVWX can use multiple government sources, so library name alone cannot establish AWC provenance. Paid AVWX hosted API entitlements and prices were not researched sufficiently to recommend it. Local engine software has no licence fee, while upstream and hosting terms still apply.

## Time, fields and rights

| Native concept | Proposed mapping |
|---|---|
| ICAO station, coordinates | Site identity and position, preserve coordinate units |
| METAR time | Observation valid instant, role observation |
| TAF issuance and forecast groups | Issue time and separate half-open valid intervals, role forecast |
| COR or AMD text | Revision evidence, not a guaranteed sortable revision number |
| P6SM | Lower bound greater than six statute miles, never exactly six |
| Cloud layers and missing ceiling | Preserve layer types/heights and unknown ceiling |
| Wind, temperature, pressure | Retain native units and quality before conversion |
| Release and receipt | Publication often unknown, receipt generated only on complete successful acquisition |
| Member and grid | Not applicable to a station report, no invented ensemble member |

#16 needs an observation role, station geometry, censored values and unorderable corrections. Payload identity alone does not order amendments. Preserve source, request, original text, date interpretation, rights and checksum. A later observation labels an outcome only. Archive access today cannot prove possession at departure.

Provider documentation establishes public access without a quoted service tariff or billing account. Registration, commercial redistribution and long-term retention rights were not fully verified. The [NWS disclaimer](https://www.weather.gov/disclaimer) was inaccessible. Keep real payload publication blocked until terms are confirmed.

## Dry budget and reproduction

For one daily CYYT METAR plus TAF lookup, assume two requests and B total response bytes. Thirty days require 60 requests, 30B transferred and up to 7B retained. Bulk uses two files per lookup, 60 requests, 30C compressed bytes plus decompression memory D, with C and D unknown. Retain only the selected reports and acquisition manifest if terms permit. Cached replay makes zero network requests.

No provider charge was identified in the cited API documentation as of 2026-12-21. USD total remains unknown until hosting, transfer and storage prices are chosen. Formula is request charges plus transferred bytes times egress price plus retained byte-months times storage price plus CPU time. No free-tier credit or unlimited quota is assumed. Stop on quota failure, unknown authorization or unsupported response. The default fallback is a compatible saved report, with an explicit age, or abstention.

Run `python3 -B docs/experiments/source-aviation/proof.py`. [Fixture](fixture.json) uses invented CYYT records with one cutoff at Jan 10 00:00 UTC and a later revision at 00:10. [Routes](routes.csv) preserves documented versus unverified capability. Checks retain observation/forecast roles and visibility bounds, exclude the amendment before arrival, preserve unknown ceiling and receipt, and exercise missing/over-quota fallback. SDK behavior and live coverage remain untested.

## Contract coverage

| Route | Artifact and scope |
|---|---|
| Station METAR and TAF | [Reports API](reports/README.md), scoped OpenAPI, named response examples and opt-in SDK recipe |
| Bulk cache | [Cache contracts](cache/README.md) describe XML/CSV downloads with local synthetic XML readers. Actual cache-to-XSD parity and CSV columns remain unverified |
| Retained records | [Synthetic fixture](fixture.json) and root proof preserve the existing replay evidence |

## Availability extension

Keep airport context and receipt-evidenced replay, with bulk XML as fallback. The [availability review](availability.md) separates METAR observations, TAF validity and late amendments. [Route dispositions](dispositions.csv) preserve the original route inventory and identify reconsideration conditions.
