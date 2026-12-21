# RDPS astronomy availability review

**Defer numerical ingestion. Keep the local proof and use the public display only as a manual fallback.** Checked 2026-12-21 UTC for #62 and the #30 seeing benchmark. This prunes an unverified operational dependency, not the scientific hypothesis that dedicated seeing guidance could help. [Recommendations](dispositions.csv) cover the four unchanged [routes](routes.csv).

## What exists and what is missing

| Route | Future information | Recommendation and limit |
|---|---|---|
| HTTPS GRIB2 | SEEI seeing and TRSP transparency forecasts, hourly leads 0–84 from 00/06/12/18 UTC runs, PS35km | Deferred for numerical comparison until current complete files and legends are verified |
| AMQP | Notifications for the same files, not independent forecasts | Deferred until the topic, envelope and complete retrieval are verified |
| Astronomy page | North American zenith seeing graphics with four cycle columns and forecast leads | Fallback for manual context only. It cannot substitute numerical fields or establish receipt of GRIB files |
| Local fixture | Invented seeing and transparency categories | Keep for offline cutoff regression only. No real future coverage |

The [official file specification](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_rdps/readme_astro-rdps-datamart-alpha_en.md) was checked on 2026-12-21 after its rendered page failed. It documents a rolling 24-hour directory and a filename example dated 2021-02-08. That example is not an archive start date. Actual publication lag, earliest and latest available runs, missing cycles and correction retention are unknown. No publication date is stated in that source. Both fields are deterministic entire-atmosphere products, not observations or an ensemble. Preserve separate category legends and never convert categories to arcseconds.

The [seeing page](https://weather.gc.ca/astro/seeing_e.html), checked on 2026-12-21, displays a modification date of 2026-12-02. That is a page date, not forecast delivery evidence. Its four cycle columns remain documented. The [earlier project audit](../../research/atmosphere.md#endpoint-checks) recorded November 4, 2025 alpha filenames alongside December 20, 2026 image runs. This review made no new directory or payload request and cannot establish that the alpha feed is still stale today or has recovered. Current graphics do not prove a replacement numerical service. The transparency display is linked in the file specification, but its current timestamps, step spacing and retention were not independently checked here. Do not transfer the file horizon to a particular displayed image without its own valid time.

## Backfill and retention

The [official FAQ source](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/faq/readme_en.md), checked 2026-12-21 with publication date unstated, describes five-year forecast retention and no online archive retrieval service. It offers retrieval or recreation under cost recovery at $118/hour with a $118 minimum. Currency and current quote need confirmation before any order. The FAQ does not guarantee astronomy variables are retained. Ask the listed archive contact for RDPS forecast SEEI/TRSP, dates, cycles, leads, EATM and PS35km domain, requesting original versions and revision provenance. No contact or order was made.

This is a possible archive inquiry route, not verified astronomy backfill. Earliest/latest astronomy archive dates, gaps, algorithm versions and changes in coverage remain unknown. Retrospective recreation, newly downloaded old forecasts and revised files cannot establish what was available at departure. Past weather observations are a different source and cannot fill missing forecast vintages. AMQP does not create an archive and a page modification date does not recover one. Retain exact files and receipt evidence prospectively if collection is separately authorized.

## Acquisition and replay contract

Use the [file guide](download/README.md) for documented filename identity and [client comparison](research.md) for Sarracenia acquisition and cfgrib decoding. The latter reads local GRIB rather than establishing download availability. No decoder or SDK was exercised against real data here. Public access does not remove client storage, compute or transfer costs. The FAQ links the provider licence, but experimental-feed retention and redistribution applicability must be confirmed before capture. No account, paid tier or entitlement was tested.

Record cycle, provider publication when known, actual first complete receipt of both fields, validity, payload identity, revision, route, grid, site extraction and separate legend versions. Member is inapplicable for this deterministic product. Missing receipt remains unknown. Preserve every replaced version and do not let an image refresh reset payload age. Verify both illustrative sites are covered and unmasked rather than assuming a broad regional map supplies usable site values. Retain model and legend changes with the provenance, since historical categories need not have stable calibration.

## Synthetic departure example

For St. John's and Whitbourne at 2027-01-10 00:00 UTC, target 02:00 UTC, the [proof](proof.py) extends the [fixture](fixture.json) with two explicit site identities. The January 9 18 UTC cycle at lead 8 is received completely at 23:50 UTC in this invented case. It is eligible under the fixture's six-hour freshness policy, which is a test rule rather than a provider service promise. A replacement 00 UTC cycle first received at 00:10 is excluded at midnight and selected at the later cutoff. Missing receipt, a missing site, wrong legend or stale payload beneath a fresh page must withhold the comparison. Neither the 2027 run nor those receipt times were observed.

#30 and #50 receive this bounded benchmark recommendation and the offline checks. Reconsider numerical acquisition when a current documented route demonstrates complete SEEI/TRSP delivery, stable legends and bounded latency at both sites. Reconsider historical analysis after astronomy-specific archive confirmation, provenance and an approved quote. Only retained timely versions can support strict replay. There is no measured forecast skill or field validation in this extension.
