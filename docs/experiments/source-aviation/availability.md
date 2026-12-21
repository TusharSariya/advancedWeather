# Aviation availability review

Keep aviation reports for airport context and retained replay, with bulk XML as a fallback. Do not prune the source, but exclude its use as a direct two-site sky forecast. Checked 2026-12-21 using public documentation only. These are research priorities, not verified live integrations. [Dispositions](dispositions.csv) cover all three unchanged [route records](routes.csv).

## Useful future information

METAR is an observation, not a forecast or a two-hour nowcast. TAF predicts terminal weather over explicit validity intervals. Wind, visibility, significant weather and cloud layers can inform airport context. Neither product establishes telescope seeing or a calibrated observing-success percentage. Missing ceiling is unknown, not zero cloud. Preserve P6SM as a bound.

The [AWC product guide](https://aviationweather.gov/help/data/) describes U.S. TAF horizons of 24 or 30 hours and six-hour scheduled issuance. FM groups can specify minute-level transitions, while other groups span intervals. Amendments supersede earlier forecasts prospectively. METAR corrections retain the original observation time. These general descriptions do not verify CYYT's Canadian issuance schedule or horizon. Read each report's validity and issuing agency. Publication dates for this guide and the API page are not displayed. Both were checked 2026-12-21. The dedicated /help/taf/ page was inaccessible, so the combined product guide supplies the semantics.

## Routes and historical coverage

| Route | Recommendation and purpose | Forecast vintages and backfill | Limits and reconsideration |
|---|---|---|---|
| Station, public | Keep for airport context | AWC documents up to 30 days of database access. Use separate METAR and TAF operations with CYYT and bounded time parameters from the scoped schema | No guarantee every original or amended TAF survives. Verify deployed paths and actual station coverage before collection |
| Bulk, public | Fallback for broad airport context | Current METAR XML/CSV and TAF XML caches replace current datasets. They are not an archive backfill route | Prefer XML. CSV interpretation remains deferred. Reconsider bulk priority if station queries fail and timely equivalent coverage is demonstrated |
| Retained, local synthetic-1 | Keep for receipt-evidenced replay | Read the locally retained immutable raw report and acquisition manifest, preserving original and amendments separately | No external historical holdings claimed. Real rights and acquisition evidence are prerequisites |

The [API documentation](https://aviationweather.gov/data/api/) advertises a rolling 30-day window, minute cache refresh, usually hourly METAR updates, 100 requests per minute and generally 400 results. These are not latency guarantees. Earliest and latest populated dates, gaps and retention of superseded reports remain unknown. A current cache has no documented historical start date. Local retention is a future policy choice, not a provider guarantee. No long-term historical TAF route is established here. A past METAR is an observation even when retrieved alongside a past forecast.

For bounded archive requests use the [station contract](reports/README.md) and its [scoped schema](reports/openapi.json). The schema names /api/data/metar and /api/data/taf while current prose names /api/site. Deployed parity is untested. This discrepancy prevents claiming a verified executable backfill. The schema documentation was inaccessible through the browser on this review, so the previously retained documentation remains the reference. No endpoint was probed. The local schema records version 4.0, not a meteorological product edition. Coverage changes and old format transitions have no verified chronology here.

[Cache contracts](cache/README.md) name metars.cache.xml.gz, metars.cache.csv.gz and tafs.cache.xml.gz under /data/cache/. Python gzip and ElementTree decode the synthetic XML locally. They do not retrieve reports. AVWX remains a station-client candidate whose actual upstream and metadata preservation need verification. It cannot establish AWC provenance by itself. Raw and structured reports represent the same observations or forecasts, not independent evidence. Raw monthless timestamps require a recorded calendar interpretation.

Public access has no documented API tariff or key requirement in the checked guide. That does not settle redistribution, retention, hosting costs or entitlement. The existing [budget and client review](README.md) retains those unknowns. No paid route, provider request, installation or spending occurred.

## Receipt and replay

Record product role, CYYT station identity, source and endpoint, raw text checksum, schema and parser versions, issue time, provider receipt or bulletin time, actual first complete local receipt, validity intervals, amendment/correction identity and provenance. Keep publication unknown when absent. Provider receipt is not local receipt. Member identity is inapplicable. Preserve cloud units and visibility qualifiers. Record incomplete or failed downloads without declaring them available. A later backfill or corrected report may support retrospective study but cannot supply a missing original receipt.

The synthetic decision is 2027-01-10 00:00 UTC, Jan 9 20:30 America/St_Johns, for 02:00 UTC. St. John's at (-52.71, 47.56) and Whitbourne at (-53.55, 47.42) remain distinct illustrative sites. CYYT is an airport context proxy only, never relabelled as Whitbourne. The [original fixture](fixture.json) supplies T1 received at 23:50 and T2 at 00:10. Its M1 deliberately shares a future valid time to exercise role separation and is not a physically timely observation claim.

The [extended proof](availability_check.py) adds synthetic issue and interval metadata. T1 covers 02:00 and is eligible at 00:00. T2 cannot change that decision, even if issued before midnight. At 00:10 it may replace T1. Missing receipt, future issue, expired validity, wrong station, incomplete report and a METAR substituted for TAF all abstain. Both sites can inspect the same airport context but neither acquires a site forecast through this test. The proof preserves unknown ceiling and the visibility bound. No real coverage on the example night or measured forecast skill is asserted.

## Handoff

For #17 retain observation identity and correction history for outcome context. For #23 require an eligible TAF interval and acquisition evidence, and keep both site outcomes unknown pending spatially appropriate inputs. Run `python3 -B docs/experiments/source-aviation/proof.py`. Expected and actual offline results pass route parity, negative recommendation tables, late amendment replay and the earlier contract tests. A verified CYYT schedule, complete vintage archive, deployed endpoint parity, retention terms and field validation could change route priorities. Until then, abstain from exact historical replay without retained evidence.
