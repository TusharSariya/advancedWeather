# OVATION availability review

Keep the numerical route for short-horizon situational updates. Prune its use as a forecast for a two-hour trip. This recommendation for #77 and #28 was checked on 2026-12-21 using public documentation and synthetic tests only.

## Forward coverage

The [SWPC product guide](https://www.spaceweather.gov/products/aurora-30-minute-forecast) describes 30–90 minutes of lead from upstream solar wind, falling to zero in current-Kp fallback. The [WMO product entry](https://www.spaceweather.gov/content/wmo/auroral-activity) gives a five-minute cadence but describes a fixed 30-minute delay. Neither undated page supplies a delivery SLA. Use native target timestamps and verified mode rather than resolving this documentation difference by assuming a fixed lead. Five-minute production does not mean five-minute forecast steps or five minutes of delivery latency. UTC cycle phase, actual publication lag and JSON-specific synchronization remain unverified. A grid supplies one target instant, not a continuous future trajectory.

## Route decisions

[dispositions.csv](dispositions.csv) joins all four unchanged [route records](routes.csv). Recommendations describe the purpose below, not operational access approval.

| Route | Recommendation and purpose | Coverage and backfill |
|---|---|---|
| Latest JSON | Keep for near-term numerical context | `https://services.swpc.noaa.gov/json/ovation_aurora_latest.json` supplies the latest grid. No dated numerical forecast archive or retention guarantee established. |
| Rendered map | Fallback for human context only | Northern and southern products show the same model. The guide links 24 hours of time-tagged images under `https://services.swpc.noaa.gov/images/animations/ovation/north/` and `https://services.swpc.noaa.gov/images/animations/ovation/south/`. This is rolling forecast imagery, not optical observations or numerical backfill. |
| Retained snapshot | Historical only for receipt-backed replay | Read authorized local saved grids with their receipt sidecars. Earliest/latest dates and gaps depend entirely on collection. No snapshots were collected here. |
| Local fixture | Keep for offline policy checks | [fixture.json](fixture.json) has invented dates and no real coverage. No update cadence, entitlement or provider archive applies. |

The product guide records development in 2009, real-time operation in 2011 and operational OVATION 2020. These dates do not establish archive coverage. The [NWS notification archive](https://www.weather.gov/notification/archive) dates SCN20-98 and its effective upgrade to October 28, 2020. The linked notice PDF was inaccessible during this review. Current payload version, first/last populated numerical dates, outage history and long-term forecast retention remain unknown. Preserve version boundaries rather than combining editions as homogeneous evidence. Rolling images cannot recover receipt times or values hidden by rendering. Re-running the model with revised historical solar wind is reconstruction, not an as-issued forecast archive.

## Retrieval and preservation

The [existing SDK comparison](README.md#sdk-choices) and [native contract](swpc/README.md) retain the candidate Python `swpc-kit` method `Client.ovation_aurora()` and standard-library saved JSON reader. No provider SDK was established. Images need a viewer, not a numerical decoder. Local reconstruction tools do not backfill operational vintages. The older service contract's unverified cadence remains a historical audit finding, refined by the WMO evidence above without asserting a JSON delivery guarantee.

Retain native Observation Time, Forecast Time, Data Format, original coordinates and units, source URL, content identity, mode evidence and model version. Record provider issue/release when available, actual first complete receipt, completeness checks, revisions and extraction method separately. Unknown publication and mode remain unknown. Preserve the same grid revision for both sites, site identity and longitude convention. No ensemble member is documented. Later retrieval timestamps cannot stand in for historical receipt.

Anonymous access documentation establishes no paid tier or guaranteed quota. Rights, permitted retention, redistribution and host charges still require confirmation from the [existing cost review](README.md#dry-workload-and-rights). Thirty requests is a planning estimate, not adequate capture for a five-minute product. This review spent nothing and downloaded no payloads. Reconsider deferred collection after rights, mode identification, actual lag and complete metadata are verified. Neither an image colour nor grid intensity is a calibrated local visual, camera or telescope success percentage.

## Worked decision and handoff

At 2027-01-10 00:00 UTC, January 9 at 20:30 in America/St_Johns, compare St. John's and Whitbourne for 02:00 UTC. Synthetic version A has a 23:50 receipt and a 01:00 target. It can inform immediate context but cannot predict 02:00. A 60-minute lead measured from midnight leaves 30 minutes when setup ends at 00:30, and is expired when setup ends at 02:10 after 130 minutes. Delivery age and travel consume lead independently of production cadence.

[proof.py](proof.py) preserves those original examples. Its [availability checks](availability_check.py) additionally reject 02:00 use, missing receipt, a 00:10 revision at midnight, Kp fallback, wrong site and image substitution. Later revision B can change a later decision but leaves midnight unchanged. These are synthetic normalized records, not evidence of native mode fields or January coverage.

#28 should retain OVATION as near-term context and abstain for a two-hour numerical forecast. An extended-horizon product needs its own evidence and authorization. Reconsider the two-hour exclusion only with documented product-specific longer lead and validated receipt/target metadata. Real archive completeness, delivery latency, SDK integration and observed skill remain untested.
