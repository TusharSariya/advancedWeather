# IGRA availability review

Keep IGRA for historical vertical-profile context, with live use deferred until station coverage, native flags and receipt latency are verified. Prune it from the forecast candidate set. It supplies neither a future horizon nor a seeing prediction. This recommendation for #66 was checked on 2026-12-21 using public documentation and synthetic evidence only.

## Coverage and delivery

The [NCEI product page](https://www.ncei.noaa.gov/products/weather-balloon/integrated-global-radiosonde-archive), undated, describes observations beginning in 1905 and near-real-time reporting at a subset of stations. Latest populated dates and Newfoundland coverage were not inspected. Temporal and vertical sampling vary by station and era. Monthly means distinguish 00 and 12 UTC samples, not forecast initialization cycles. The page currently warns of migration delays. No numeric delivery SLA or guaranteed retention was established.

The [directory guide](https://www.ncei.noaa.gov/pub/data/igra/igra2-readme.txt), updated 2025-09-04, dates replacement of 2.0 by 2.2 to February 2023. Supplemental BUFR reports fill missing station-days and are downsampled. A retrieved historical file can therefore contain information absent from the original decision. Unchanged filenames do not imply unchanged bytes.

| Route | Availability and backfill | Recommendation for this study |
|---|---|---|
| Inventory | `doc/igra2-station-list.txt` under the web root below. Current catalogue context, no future validity horizon or verified historical editions | Keep for station discovery. Preserve the edition and consult station history before geographic matching |
| Recent station | `access/data-y2d/<station>-data.txt.zip`. Guide describes current or previous year, while product page describes one to three recent years. Do not assume a fixed rolling retention | Deferred for departure-time context until coverage and latency are measured |
| Full station | `access/data-por/<station>-data.txt.zip`. Station-specific observation history, not historical forecast vintages | Historical only for moisture layers and inversions. Requires dated QC and station metadata |
| Monthly and derived | `access/monthly-por/` and `access/monthly-upd/` provide full history and last available month. `access/derived-por/<station>-drvd.txt.zip` provides sounding-derived diagnostics | Historical only. Monthly aggregates cannot replace an individual sounding. Derived diagnostics require separate field and quality validation |
| Local fixture | Invented normalized profile and local ZIP envelope | Keep for policy regression only. No coverage evidence |

The documented web root is `https://www.ncei.noaa.gov/data/integrated-global-radiosonde-archive/`. Use the station identifier from the catalogue, then the appropriate ZIP and its format document. The existing [download contract](download/README.md) also describes the `/pub/data/igra/data/` transport. These are alternate delivery paths, not independent observations. Full history is the backfill route when recent files no longer contain a launch. Exact earliest/latest dates, missing levels and gaps remain station and variable specific. No archive of every prior delivered revision was established. Monthly update and sounding update schedules do not establish actual receipt.

Pressure, temperature, geopotential height, humidity and wind describe observed levels, with elapsed time needed for ascent timing. Monthly means lose individual-event detail. Derived moisture and stability quantities are calculations on soundings rather than independent measurements. No route supplies ensemble members or a future forecast time grid. No launch cadence for the illustrative station was verified.

## Capture and client limits

Retain the 11-character station ID, source version, native header and levels, launch and nominal time separately, elapsed time, units, flags, station metadata edition, payload identity, revision provenance and first complete receipt. Record provider publication when known and leave it unknown otherwise. A scheduled launch is not publication. A later backfill cannot reconstruct our receipt. Keep observation validity separate from the target observing window, and keep model issue/member inapplicable.

The [SDK assessment](README.md#sdk-matrix) and [offline recipe](download/recipes.py) nominate Siphon, with ZIP/plain-text transport and native parsing still requiring parity checks. Generic download success cannot establish valid humidity flags. Native format requests on the primary host failed during this check, so existing parsing limitations remain. Anonymous distribution is documented, but no fee schedule, quota, redistribution grant or entitlement guarantee was established. See the [dry cost model](README.md#dry-cost-and-access). No downloads, installation or spending occurred.

## Synthetic departure example

At 2027-01-10 00:00 UTC, compare St. John's and Whitbourne for 02:00 UTC. The [proof](proof.py) extends the existing invented 900 hPa profile with an explicit synthetic station identity. Both sites may use it as shared regional context only after a separate representativeness decision. It does not become two independent observations or predict conditions at either site at 02:00.

A 23:00 launch completely received at 23:50 is eligible under the illustrative two-hour maximum age. A revision arriving at 00:10 leaves the midnight selection unchanged. Missing receipt, a later launch, a different station, an incomplete profile, a monthly mean masquerading as a profile or an older sounding is excluded. The age threshold is a synthetic policy choice, not measured operational suitability. Missing humidity remains unknown, never dry air.

[Dispositions](dispositions.csv) cover the five unchanged [route keys](routes.csv). No route is rejected merely for incomplete documentation. #23 and #31 receive historical context and a conditional live candidate. Reconsider live collection only after native decoding, station continuity, actual latency and incremental held-out value are demonstrated. Reconsider monthly or derived products only for an explicitly defined diagnostic use. Fixture success supplies no field observations, optical-turbulence validation or forecast skill.
