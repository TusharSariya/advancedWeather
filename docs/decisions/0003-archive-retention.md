# ADR 0003 · Dual-layer archive retention and live/historical tier separation

**Status** · Proposed December 24, 2026 under #902 (parent #900). Companion to [ADR 0001](0001-forecast-availability.md) and [ADR 0002](0002-provider-fidelity.md). This record proposes retention, licensing and sync-safety rules; it authorizes no spending, deployment, live collection or change to the approval process.

## Context

Milestone 7 extends coverage from the Avalon pilot to the full Island of Newfoundland (`46.5°–51.7°N, -59.5° to -52.5°W`) with a 1-year historical archive (`2025-12 → 2026-12`), a rolling WeatherNext 3 window (`-2w → +15d`, 1 daily `18Z` run), and offline-first auto-sync on app open.

Without a clear boundary, three failures occur:
1. Backfilled historical data silently overwrites or masquerades as an as-issued forecast available at an earlier departure (violating [ADR 0001](0001-forecast-availability.md)).
2. Stale forecasts or real-time experimental WeatherNext 3 data (`valid_utc >= now` or `< 1 h` old) are served past expiry or redistributed outside provider terms.
3. Unbounded auto-sync drains disk or triggers billable Requester Pays cloud requests without explicit owner authorization.

## Options

| Option | Decision-time fidelity | Licensing & cost safety | Offline UX |
|---|---|---|---|
| Single mutable cache keyed by valid hour | Fails: discards original vintages and masks staleness | Weak: mixes real-time restricted rows with open historical rows | Partial: overwrites prior state |
| On-demand cloud fetch with no local retention | Fails: cannot replay offline or audit late arrivals | High recurring egress risk on Requester Pays buckets | Fails offline |
| **Dual-layer append-only local archive with strict tier separation (proposed)** | Preserves immutable forecast vintages and receipt metadata | Isolates real-time WN3 terms, open-data licences and `$0` default auto-sync | Works offline from last complete commit |

## Decision

### 1. Dual-layer append-only, no-purge local archive

Maintain two logically distinct layers in the private local archive (outside the Git checkout, `0o600`/`0o700` permissions):

- **Per-source SQLite catalog layout (`catalogs/<source>.sqlite`):** New and migrated archives store one SQLite catalog per provider source under `<archive_dir>/catalogs/<source>.sqlite` while keeping the shared content-addressed blob store at `<archive_dir>/blobs/<source>/<sha256[:2]>/<sha256>.bin`. Splitting catalogs eliminates cross-source SQLite write-lock contention during parallel multi-source backfills and concurrent app-open refreshes (e.g., slow GOES-19 fetches never block fast Horizons, OVATION, station, or HRDPS updates or read-only `/avalon/nl/inspect` queries on other sources).
- **Legacy compatibility:** An existing single-file `<archive_dir>/catalog.sqlite` archive still opens in place for reads and writes (`layout = "legacy"`), with one SQLite write lock shared by all sources. Readers that must not modify it, including `/avalon/nl/inspect` and the causal backtest, open it read-only. `python -B -m avalon.nl_archive migrate-per-source` splits it into `catalogs/<source>.sqlite`, verifies row counts and digests, then renames the original to `catalog.sqlite.legacy-bak`. Stop every process that writes to the archive first. The command does not lock them out, and rows they commit during the split can be lost.
- **Dual-layer append-only retention:** Within each source catalog:
  - **`departure_18z` (immutable vintage layer):** keyed by `(source, run_utc, revision, lead_hour, field, spatial_cell, member)`. Never purge or overwrite an existing vintage. Store `run_utc`, `release_utc` (nullable when provider omits it), `readiness_utc`, `receipt_utc` (actual first complete local receipt), `valid_utc`, `content_sha256` and `tier`. Late arrivals create new revisions and cannot affect an earlier decision cutoff ([ADR 0001](0001-forecast-availability.md)).
  - **`latest_valid` (convenience query view):** materialized view / latest eligible record per `(source, valid_utc, spatial_cell)` derived from retained records, always carrying its backing vintage identity, `tier` and freshness status. It never deletes underlying `departure_18z` rows.

### 2. Strict `live` vs `historical_archive` tier separation

Every stored record and API response carries an explicit tier:

- **`live` (`valid_utc >= now` or active operational window):** forecasts for future or immediate observing decisions. Must display freshness age and expiry. Stale forecasts (past provider update expectation or local freshness limit) must never be presented as current live advice; mark stale/unavailable with cause visible ([ADR 0002](0002-provider-fidelity.md)).
- **`historical_archive` (`valid_utc < now`):** retrospective verification, context and backtest layers. A backfilled archive record without an original pre-decision `receipt_utc` is labeled `retrospective_backfill` and excluded from strict decision-time replay.

### 3. Google WeatherNext 3 (`-2w → +15d`) private retention guardrails

Per Google's [WeatherNext disclaimers](https://developers.google.com/weathernext/guides/disclaimers) and [Terms of Use](https://storage.googleapis.com/weathernext-public/terms-of-use.pdf), verified December 24, 2026:

- **Time-based licensing boundary (1-hour rule):** data relating to valid times **less than 1 hour old or in the future** is governed by the *GDM Real-Time Weather Forecasting Experimental Data Terms of Use* (experimental, "as-is", not official warnings, restricted redistribution). Data relating to valid times **1 hour old or older** transitions to **CC BY 4.0** (attribution to Google LLC).
- **Private local archival only:** retain `-2w → +15d` (1 daily `18Z` run) strictly inside the private local archive with rights tag `owner-personal-experiment-private-no-redistribution` for any record acquired while real-time/future. Never commit raw WeatherNext payloads, credentials or local paths to Git or public attachments.
- **Warning disclaimer:** WeatherNext outputs are experimental AI predictions and must never be displayed as official Environment and Climate Change Canada forecasts, watches or warnings.
- **Budget hard ceiling:** `gs://weathernext_3_0_0_ensembles/` (`us-east1`) uses **Requester Pays**. Any live pull requires separate owner authorization and an active budget ledger reservation capped at **`$10.00` USD** (see the [M7.1.2 cost audit](../experiments/m7/audit/README.md)). Note that the existing M5 importer (`poc/map/server/m4/wn3/expanded.py`) enforces a 7-day (`604800` s) local expiry guard; expanding private retention to `-2w → +15d` requires an explicit, separately reviewed code change rather than bypassing that check.

### 4. Open-data licensing and attribution summary

| Source family | Primary licence / terms | Redistribution & attribution |
|---|---|---|
| NOAA AWS Open Data (`noaa-goes19`, `noaa-gefs-pds`, `noaa-ghcn-pds`) | NODD open data / U.S. Gov public domain (17 U.S.C. § 105) | Free to use/retain; credit NOAA (and respective program), no implied endorsement |
| NOAA SWPC OVATION | U.S. Gov public domain | Free to use/retain; credit NOAA/SWPC, no implied endorsement |
| ECCC MSC (`api.weather.gc.ca`, Datamart/HPFX HRDPS) | Open Government Licence – Canada / ECCC Data Servers End-use Licence v2.1 | Free to use/retain; credit ECCC / Open Government Licence – Canada |
| `dynamical.org` HRDPS Icechunk Zarr | CC BY 4.0 + ECCC Data Servers End-use Licence v2.1 | Free to use/retain with dual attribution |
| `dynamical.org` ECMWF IFS ENS and AIFS ENS (checked December 24, 2026) | CC BY 4.0 + [ECMWF Terms of Use](https://apps.ecmwf.int/datasets/licences/general/) (additional terms), as listed by the [IFS](https://stac.dynamical.org/ecmwf-ifs-ens-forecast-15-day-0-25-degree/collection.json) and [AIFS](https://stac.dynamical.org/ecmwf-aifs-ens-forecast/collection.json) STAC collections | Private local archive; show the collection attribution (ECMWF data processed by dynamical.org) and both licences with values |
| NRCan MRDEM 30 m STAC | Open Government Licence – Canada | Free to use/retain; credit NRCan / CanElevation Series |
| NASA Earthdata (`VNP46A2`, `MOD10C1`) & JPL Horizons | CC0 1.0 / U.S. Gov public domain | Free to use/retain; include dataset citation/DOI and access date |
| NRCan `STJ` magnetometer | **Mixed:** Open Government Portal metadata under OGL-CA; 2019-03-01 magnetic data guide restricts third-party sale/distribution without written permission | **Private local non-redistributed archive only** until written redistribution rights are confirmed |

### 5. Offline-first auto-sync safety rules

- App-open sync reads the local archive first and serves retained data immediately when offline, throttled or missing credentials.
- Auto-sync defaults to **`$0` public anonymous feeds only**. Paid/Requester Pays sources (including WeatherNext 3) never auto-trigger without an explicit, active owner budget grant and ledger reservation.
- Writes stage atomically, verify checksums, schema, units, coordinates and quality flags before committing, and never delete prior valid data on partial failure, timeout or schema mismatch.
- Missing or invalid source records stay explicitly marked unavailable with reason; never coerce missing values to `0`.

## Consequences and limits

- Storage grows monotonically over time (bounded in practice by spatial cropping to Newfoundland and compressed storage).
- Historical backfill of sources lacking a complete 1-year public archive (HRDPS prior to `2026-07-09`, OVATION numerical grids) must remain explicitly labeled as partial/unavailable rather than gap-filled silently.
- Existing historical audit dates and M4/M5/M6 release evidence remain untouched.

## Review trigger

Revisit this ADR if Google changes WeatherNext Terms of Use, GCS pricing or retention; if NRCan clarifies `STJ` redistribution terms in writing; if the project expands beyond private local storage; or if a measured skill study or commercial use is proposed. Preserve [ADR 0001](0001-forecast-availability.md) late-arrival isolation in any successor.
