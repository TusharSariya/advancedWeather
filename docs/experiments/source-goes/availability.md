# GOES availability for the observing comparison

Keep native GOES-East observations as departure context. They supply no future forecast vintage, initialization cycle or two-hour prediction. Prune unverified mirrors from implementation planning for now. Keep STAR only for visual inspection. These recommendations cover #56 for #50 and #24 and were checked on 2026-12-21 using public documentation only.

## Routes and useful times

| Existing route | Disposition and purpose | Timing and backfill |
|---|---|---|
| cloud | Keep native observation context | Discover the explicit platform bucket and product/year/day-of-year/hour prefix, then retain the exact NetCDF object key. Current full-disk scans normally occur every ten minutes. Delivery follows processing, with no verified maximum latency. |
| ncei | Historical only for retrospective observation comparison | AIRS or CLASS orders selected by platform, product, sector and scan interval. Registered subscriptions exist but are not selected as the departure path. Queue time and archive completeness are unknown. |
| star | Keep human image inspection | Canada day/night composite is a rendered observation loop, not a numerical optical-depth service or an established historical archive. No verified earliest retained image or retention guarantee. |
| mirror | Deferred pending exact inventory | No selected endpoint, dates, latency, SDK or entitlement. Reconsider after matching native identities and terms. A duplicate copy adds no independent observation. |

[Dispositions](dispositions.csv) cover the four existing [route identities](routes.csv) without modifying them. The [client matrix and cost formulas](README.md) and [native contract](s3/README.md) remain applicable. GOES-2-Go discovery requires verified platform support. Boto3 transports native files and Satpy decodes L1b locally. Neither establishes L2 decoding or receipt history. Public NODD data have attribution and modification conditions. Consumer storage, processing and transfer need a separately bounded budget. Portal rights and quotas remain unresolved.

## Historical coverage and changes

[NCEI's product table](https://www.ncei.noaa.gov/products/goes-terrestrial-weather-abi-glm) is undated and checked on 2026-12-21. Radiance and CMIP public starts are 2017-02-28 for G16, 2018-08-27 for G17, 2022-05-11 for G18 and 2024-10-01 for G19. Clear-sky mask starts differ for G16 at 2017-04-19. These are publication boundaries, not proof of complete retained scans. NCEI warns of migration delays in archival and ordering. Product maturity and nighttime quality need separate verification.

The [CLASS platform history](https://aev.class.noaa.gov/release/data_available/goes/index.htm), undated and checked the same day, lists G16 through 2025-04-07, G17 through 2023-01-10 and G18/G19 to present. G16 became East on 2017-12-18, replacing G13. Pre-ABI imager archives are not interchangeable ABI observations. West-platform coverage is not an equivalent Newfoundland fallback without geometry checks. CLASS explicitly warns of gaps.

The [NODD registry](https://registry.opendata.aws/noaa-goes/), undated and checked the same day, advertises an April 4, 2025 East transition and G16 reprocessed L1b for early 2018 through end 2024. Its planned transition wording and CLASS's April 7 G16 endpoint must not define an exact operational handover without further verification. Reprocessing changes calibration and format and can still have gaps. It is retrospective research material, not a replacement for originally received operational bytes. The registry describes immediate addition when available, not a delivery SLA or indefinite retention promise.

[NOAA's scan-mode documentation](https://www.star.nesdis.noaa.gov/atmospheric-composition-training/satellite_data_abi_scan_modes.php), undated and checked on 2026-12-21, dates default Mode 6 to 2019-04-02. Full disk is ten minutes, CONUS five minutes and mesoscale one minute. Earlier Mode 3 full disk was fifteen minutes. Do not impose today's cadence on historical gap checks. Sector coverage must include both Newfoundland sites.

L1b radiance, CMIP brightness temperature or reflectance, categorical cloud mask, cloud-top height and cloud optical depth remain distinct observations. Their valid interval is the scan, not a future target. Optical-depth nighttime applicability and product-specific historical start/end dates beyond those above remain unverified, so numerical optical-depth use is deferred. No source here supplies a static edition, event prediction or independently validated nowcast. Deriving motion or a two-hour forecast would require a separately approved experiment.

The exact earliest and latest objects and gaps by band, product and sector were not inspected. Backfill uses platform-specific public buckets listed in the registry or explicit AIRS/CLASS orders, with product and processing identity retained. There is no historical forecast archive on these routes. Reacquiring an old scan today supports retrospective observation analysis but cannot recover first receipt at an old departure.

## Synthetic departure replay

For St. John's and Whitbourne at 2027-01-10 00:00 UTC, target 02:00 UTC, the invented [fixture](fixture.json) supplies G19 C13 full-disk radiance from 23:50, received at 23:59. The [proof](proof.py) adds two site aliases and a synthetic twenty-minute freshness limit. This is a test policy, not a measured useful lifetime. Both sites may use the scan as context at departure, neither receives a forecast for 02:00. Local display is 9 January 20:30 and 22:30 in America/St_Johns.

Missing receipt excludes the scan. A correction received at 00:10 leaves the midnight selection unchanged and becomes eligible only at the later cutoff. Wrong platform, band, incomplete site coverage, stale or future scans and RGB substituted for radiance are rejected. The existing tests separately reject RGB as optical depth and deduplicate mirrors. The tests validate policy on invented values, not satellite quality or observed skill.

Record scan start/end, processing creation time, publication evidence when known, first complete receipt, revision and payload identity separately. Preserve platform, sector, band, product edition, quality, projection, site extraction and provenance. Member identity is inapplicable. Keep prior versions and cutoff manifests. A corrected archive with no original receipt remains a reconstruction.

Handoff to #24 should keep native context and human inspection, use NCEI for historical comparisons, and defer mirror integration and numerical optical depth. Reconsider after authorized coverage, night quality, client and latency validation. Any future forecast role needs held-out skill evidence and an explicit model proposal. No provider payload, cloud request or billable operation was performed.
