# M7 · Island of Newfoundland 1-Year Archive, Live Sync & Causal Backtest Report

**Status:** Wave 4 report complete (`#911`, parent `#900`) · **Date:** 2026-12-24 UTC · **Cloud spend during this run:** **`$0.00`**

This report summarizes the completed Milestone 7 pipeline (`#901`–`#911`), exact commands to launch the app with non-blocking auto-sync and run the resumable 365-day backfill, the bounded **real live `$0` provider capture** into the private local archive, verified **WeatherNext 3 Requester Pays dry-run cost quotes**, **synthetic offline verification suites** (strictly separated per [ADR 0002](../../decisions/0002-provider-fidelity.md)), and remaining open gates.

Related records:
- [ADR 0001 · Forecast availability](../../decisions/0001-forecast-availability.md)
- [ADR 0002 · Provider fidelity](../../decisions/0002-provider-fidelity.md)
- [ADR 0003 · Dual-layer archive retention and live/historical tier separation](../../decisions/0003-archive-retention.md)
- [M7.1.2 · Retention rights, free 1-year sources and WN3 chunk-cost audit](audit/README.md)

---

## 1. Milestone 7 component inventory (`#901`–`#911`)

| Issue | PR / Commit | Component | Module(s) |
|---|---|---|---|
| `#901` | PR `#912` (`3361180`) | Append-only local Island of Newfoundland archive (Blosc2/zlib, dual `latest_valid` + `departure_18z`, read-only replay safe) | `poc/map/server/avalon/nl_archive.py` |
| `#902` | PR `#913` (`aa95106`) | Retention governance, free 1-year source audit & WN3 chunk-cost audit | [audit/README.md](audit/README.md), [ADR 0003](../../decisions/0003-archive-retention.md) |
| `#903` | PR `#914` (`02e287c`) | GOES-19 ABI (`ACMF`, `CODF`) & ECCC/GHCNh station truth ingestor | `poc/map/server/avalon/nl_truth_ingest.py` |
| `#904` | PR `#916` (`7c79923`) | Regional JPL Horizons (`7×6`), MRDEM 30 m (`CGVD2013`) + on-demand HRDEM/Overture, STJ magnetometer, SWPC OVATION & VIIRS/MODIS context ingestor | `poc/map/server/avalon/nl_context_ingest.py` |
| `#905` | PR `#915` (`09f0cca`) | ECCC HRDPS 2.5 km ingestor (`MSCDatamart`, `dynamical.org` Zarr, optional local CaSPAr; explicit pre-`2026-07-09` gap) | `poc/map/server/avalon/nl_hrdps_ingest.py` |
| `#906` | PR `#917` (`60f7917`) | NOAA GEFS v12 31-member `.idx` byte-range ingestor & V4 adapter | `poc/map/server/avalon/nl_gefs_ingest.py` |
| `#907` | PR `#918` (`5a8ff46`) | Google WeatherNext 3 64-member NL ingestor (`53×71`, `6-chunk`/`5-chunk`, hard pre-transfer budget guard) | `poc/map/server/avalon/nl_wn3_ingest.py` |
| `#908` | PR `#920` (`242e2b4`) | Non-blocking app-open `SyncManager` & privacy-safe freshness/inspect API endpoints | `poc/map/server/avalon/sync_manager.py` |
| `#909` | PR `#921` (`bd7b250`) | NL archive, sync pill & date scrubber wired into Avalon UI | `poc/map/server/avalon/nl_sync_island.mjs` |
| `#910` | PR `#919` (`a89c40a`) | Causal 365-night Island of Newfoundland V4 backtest engine (`18Z` cutoff, read-only archive) | `poc/map/server/avalon/backtest_year.py` |
| `#911` | This PR | Resumable single-command backfill CLI (`$0` default, billable WN3 gated behind `--include-billable --gcp-project`), bounded live `$0` verification & M7 report | `poc/map/server/avalon/backfill_nl_year.py` |

> **Real-world decoder fixes caught during live `$0` ingestion in `#911`:**
> 1. `nl_hrdps_ingest.py`: ECCC MSC Datamart analysis GRIB2 files (`lead_hour=0`) report `endStep="0m"` rather than `"0"`; parser now accepts exact whole-hour `m`/`s`/`h` suffixes while still rejecting fractional hours (e.g., `"30m"`).
> 2. `nl_truth_ingest.py`: `h5py` (`3.16.0`) returns 1-element 1D NumPy arrays for HDF5 scalar attributes (`scale_factor`, `add_offset`, `_FillValue`, `goes_imager_projection.*`); added `_h5_scalar(...)` coercion in the `h5py` backend.

---

## 2. Commands: launch, backfill, inspect & backtest

All real provider data lives strictly outside Git under `~/.local/state/advancedWeather/nl-archive/` (`0o700` directories, `0o600` per-source catalogs under `catalogs/<source>.sqlite`, shared content-addressed blobs under `blobs/<source>/...`; legacy single-file `catalog.sqlite` archives still open for both reads and writes, with one write lock shared by all sources, until migrated).

### Non-destructive migration to per-source catalogs (`catalogs/<source>.sqlite`)

> **Stop every process that writes to this archive before running the real migration**, including backfills, individual ingestors and an Avalon server with auto-sync. The CLI takes no lock to exclude them. It reads the legacy rows once, writes and verifies the new catalogs, then renames `catalog.sqlite` to `catalog.sqlite.legacy-bak` and removes the old `-wal` and `-shm` files. Rows committed by another process after that read are missing from the new catalogs and can be lost. Restart those processes after migration so they detect the new layout.

```bash
# Preview the split plan without migrating:
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m avalon.nl_archive migrate-per-source --dry-run

# Execute verified split (retains catalog.sqlite.legacy-bak):
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m avalon.nl_archive migrate-per-source
```

### Dry-run plan & WN3 cost quote (`$0.00`, zero network, zero writes)
```bash
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m avalon.backfill_nl_year --dry-run --days 365 --wn3-days 14
```

### Resumable full 365-day `$0` backfill (skips billable WN3 by default)
```bash
PYTHONPATH=poc/map/server:. uv run --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c --with h5py \
  python -B -m avalon.backfill_nl_year --days 365
```
*Re-run the same command to resume cleanly after any interruption or network error; completed sources and source-level cursors are preserved in `catalogs/<source>.sqlite` (or legacy `catalog.sqlite`) with zero destructive purge.*

Optional backfill concurrency and filtering flags:
- `--workers N`: fetch threads within each grid ingestor (`1..32`, default `8`).
- `--goes-night-only`: archive only GOES-19 hours with solar altitude at or below `-6.0°` at the NL center. This leaves daytime hours out of the archive, so the standard command above omits it.

Cross-source flags, available once [#932](https://github.com/TusharSariya/advancedWeather/issues/932) is merged:
- `--source-workers N`: maximum number of sources backfilled at once (`1..5`).
- `--sequential-sources`: backfill one source at a time, for example on a constrained host.

### HRDPS runs from dynamical.org (`2026-07-09` until the Datamart window)
Runs older than the ~30-day Datamart window need the `dynamical-catalog` package (Python 3.12+). Without it they are reported once and skipped. Add `--with dynamical-catalog` to the backfill command above, or run the ingestor alone:
```bash
PYTHONPATH=poc/map/server:. uv run --python 3.13 --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  --with dynamical-catalog==1.1.1 \
  python -B -m avalon.nl_hrdps_ingest --archive-dir <TEMP_ARCHIVE_DIR> --backend dynamical \
  --start-utc 2026-09-01T00:00:00Z --end-utc 2026-09-01T00:00:00Z --lead-hours 0-24
```
See the [one-run trial](hrdps-dynamical-trial.md) for pinned versions, value checks and the measured size of the full fill.

### ECMWF IFS and AIFS ensembles (`$0.00`, added under [#945](https://github.com/TusharSariya/advancedWeather/issues/945))

| | IFS | AIFS |
|---|---|---|
| Archive source id | `ecmwf-ifs-ens` | `ecmwf-aifs-ens` |
| `--sources` id | `ecmwf-ifs` | `ecmwf-aifs` |
| App sync id | `nl-ecmwf-ifs` | `nl-ecmwf-aifs` |
| Backfilled past | 00 UTC runs | 06 UTC runs |

Both need Python 3.12+ with `icechunk>=2`, `xarray` and `zarr`. Without them backfill and the app's sync status report `ECMWF ingest needs Python 3.12+ with icechunk>=2, xarray and zarr` for these two sources only. Values already archived still display.

Backfill one year, plus the newest complete run of each, total cloud to 15 days:

```bash
PYTHONPATH=poc/map/server:. uv run --python 3.13 --with 'icechunk>=2' --with xarray --with zarr \
  --with fastapi --with httpx --with numpy --with uvicorn --with numcodecs --with blosc2 \
  --with eccodes --with google-crc32c \
  python -B -m avalon.backfill_nl_year --days 365 --sources ecmwf-ifs,ecmwf-aifs
```

Re-run it to resume. Missing or failed runs are retried and the `--json` report gives their count as `coverage_gap_count`. For every source in one command, use `--sources all` and add `--with h5py`.

All four AIFS runs a day, about four times the download of 06 UTC alone:

```bash
PYTHONPATH=poc/map/server:. uv run --python 3.13 --with 'icechunk>=2' --with xarray --with zarr \
  --with fastapi --with numpy --with numcodecs --with blosc2 \
  python -B -m avalon.nl_ecmwf_ingest --source ecmwf-aifs-ens --cycle-hours 0,6,12,18 \
  --start-utc 2025-12-24T00:00:00Z --end-utc 2026-12-24T00:00:00Z
```

This command prints the gaps by run and lead.

Run the app with app-open refresh and the ECMWF packages:

```bash
ADVANCED_WEATHER_AUTO_SYNC=1 PYTHONPATH=poc/map/server:. uv run --python 3.13 \
  --with 'icechunk>=2' --with xarray --with zarr --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c --with h5py \
  python -B -m poc.map.server.app
```

Then open `http://127.0.0.1:8000/avalon`. `ADVANCED_WEATHER_OFFLINE=1` turns refresh off.

Each refresh reads all cycles of the last 48 hours, skipping complete stored runs. After days away it reaches back to the newest stored run, at most 14 days; run the backfill again for longer gaps. Refresh happens when the app opens or on request, at most every 6 hours per source unless forced. It has no background timer.

Limits for the [backtest](https://github.com/TusharSariya/advancedWeather/issues/947):
- AIFS steps are 6-hourly, so it has no value from 01:00 to 05:00 UTC and reports unavailable.
- IFS has one step (03:00 UTC) in that window up to 144 hours, then none, so the day 7 and day 14 leads are unavailable.
- Backfilled runs were received after the decision time and are excluded from strict replay ([ADR 0001](../../decisions/0001-forecast-availability.md)).

One live check on December 24, 2026 used the backfill command with `--days 0` and an explicit temporary archive. It stored the 00 UTC IFS run (85 steps) and the 06 UTC AIFS run (61 steps), both to 360 hours, with 6.9 MB of data in about 19 s. A year was not run.

### GEFS and HRDPS app-open refresh (`$0.00`, [#961](https://github.com/TusharSariya/advancedWeather/issues/961))

Opening the app fetches the newest published run and fills recent missed days. It takes less than the providers publish, to bound the download.

| | GEFS | HRDPS |
|---|---|---|
| Newest published run | Total cloud, 3-hourly to +24 h and 6-hourly to +48 h. No +0 h, which has no total cloud | Cloud, temperature, humidity and wind speed, hourly to +24 h |
| Missed days | 06 UTC runs at +18 and +24 h | Every run, total cloud at +0 to +5, +12 and +18 h |
| Look-back | 7 days | 3 days |
| Download for the newest run | about 210 MB | about 260 MB |
| Download for a full look-back | about 250 MB | about 220 MB |

The look-back goes no further than the oldest stored run; an empty archive reaches back 30 hours. It also adds these missed-day hours to a partly stored run. Longer gaps and other leads need a backfill. Sizes come from the measurements below and vary with the fields' compression.

A run that has started but is not on the provider's server yet shows as **not published yet**, not as an error or as up to date. The app asks again on an open at least 15 minutes later, or at once with the refresh button. It is an error if a run is still missing 10 h (GEFS) or 8 h (HRDPS) after it started, or if a fetch fails. A GEFS lead is stored only when its members download completely, or once the run is 10 h old and NOAA has no file for a member. One pass stops at the first failed fetch (an HRDPS slice the archive refuses is skipped and reported instead) and starts no new lead after 10 minutes (GEFS) or new file after 15 minutes (HRDPS); the next one continues from what is stored. Each HRDPS slice points to a grid-coordinate record named by the SHA-256 of its coordinates, so later passes reuse it and different coordinates get their own. HRDPS visibility is not requested: the Datamart file it names was absent on December 24, 2026.

Measured on December 24, 2026 at 19:40 UTC, into a temporary copy of the archive catalogs with the 18 UTC runs not yet published:

| Pass | Requests | Downloaded | Time |
|---|---|---|---|
| GEFS, new 12 UTC run | 746 | 209 MB | 18.4 s |
| HRDPS, second half of the 12 UTC run and 6 missed hours of an older run | 56 | 142 MB | 9.3 s |
| GEFS again, nothing new | 1 | under 1 kB | 0.6 s |
| HRDPS again, nothing new | 2 | under 1 kB | 0.9 s |

A whole HRDPS run is 100 files of 258 MB (sizes read from the server, not downloaded).

### Optional billable WeatherNext 3 (`-2w → +15d`) dry-run & gated flag
```bash
# Quote exact shard/byte/USD plan ($0.00 spent):
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m avalon.nl_wn3_ingest --dry-run --chunk-mode 6-chunk --fields cloud4

# Orchestrator strictly blocks --include-billable unless --gcp-project <PROJECT>,
# remaining --max-cost-usd headroom, AND an explicit RangeTransport are supplied:
python -B -m avalon.backfill_nl_year --sources wn3 --include-billable \
  --gcp-project <AUTHORIZED_PROJECT_ID> --max-cost-usd 10.00
```

### Launch Avalon UI with non-blocking app-open auto-sync (`$0` public feeds only)
```bash
ADVANCED_WEATHER_AUTO_SYNC=1 PYTHONPATH=poc/map/server:. \
  uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m avalon.server
```

### Read-only causal backtest against local `nl-archive`
```bash
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m avalon.backtest_year --start-date 2025-12-24 --end-date 2026-12-23 --lead-days 1
```

---

## 3. Verified real live provider captures (`$0.00` spent, 2026-12-24 UTC)

These measurements come from **real live public provider responses** captured into the private local archive `~/.local/state/advancedWeather/nl-archive/` (`0o700` dir, `0o600` `catalog.sqlite`). **No synthetic data is mixed into this section.**

### Private local archive coverage summary (`NLArchive.coverage_summary()`, read-only)

- **Archive totals:** `19` grid slices + `1,432` JSON records = `1,451` unique content-addressed blobs, **`4,658,230` B (`4.44 MiB`)** stored (`catalog.sqlite` = `3,338,240` B), `blosc2_available = true`, `read_only = true`.

| Source | Status | Records | Valid UTC span | Stored bytes | Wall time | Notes (real provider behavior) |
|---|---|---:|---|---:|---:|---|
| `noaa-swpc-ovation` | `ok` | 1 | `2026-12-24T02:03Z` | 1,222 B | 0.90 s | Live snapshot; `expires_utc = 2026-12-24T02:33Z` |
| `jpl-horizons` | `ok` | 42 | `2025-12-24T01Z .. 2026-12-10T01Z`* | 2,210,125 B | 46.53 s | 42/42 anchor×target pairs: full `-365d → +15d` for `st-johns` & `whitbourne` (12 tables, 21.06 s) + `-14d → +15d` for remaining 5 NL anchors (30 tables, 25.47 s) |
| `eccc-climate-hourly` | `ok` | 1,388 | `2026-11-24T05Z .. 2026-12-23T03Z` | 898,634 B | 3.66 s | `CYYT` (`8403505`) & `CYQX` (`8401703`), 30-day pull, 0 errors |
| `eccc-hrdps` | `ok` | 16 slices (+1 geom) | `2026-12-23T18Z .. 2026-12-24T18Z` | 1,526,449 B | 19.46 s + 20.53 s retry | Live MSC Datamart `2026-12-23T18Z` (`lead=0, 6, 12, 24`, `TCDC/TMP/RH/WIND`, cropped `308×311`); retry filled 3 `lead=0` slices after `endStep="0m"` fix |
| `noaa-gefs-v12` | `ok` | 1 (31 members) | `2026-12-24T00:00Z` | 12,784 B | 8.14 s | `2026-12-23T18Z` `f006`, `pgrb2sp25`, `TCDC`; **31/31 members**, 31 `.idx` + 31 HTTP `Range` GETs, `18,119,897` B fetched → `12,784` B NL crop (`full_file_downloaded: false`) |
| `goes19-abi` | `partial` (1/2 h) | 2 slices (`acm`, `acm_dqf`) | `2026-12-24T00:00:20.5Z` | 9,016 B | 4.44 s retry | Real `ABI-L2-ACMF` NetCDF-4 decoded with `h5py 3.16.0` after scalar-attr fix; `01:00Z` rejected by ADR 0001 clock guard (`release_utc=01:10:19.3Z > received_utc=01:00:00Z` from fixed test `now_utc`) |

*\*`jpl-horizons` `max_valid_utc` reports chunk start time (`2026-12-10T01:00:00Z` for the `-14d → +15d` tables); checkpoint `last_valid_utc` extends through `2027-01-08T01:00:00Z`.*

### Sample decoded real values & scientific observations

- **NOAA GEFS v12 `TCDC` (`2026-12-23T18Z`, `f006`, valid `2026-12-24T00:00Z`, 31 native members):**
  - `st-johns`: `min = 36.0%`, `median = 96.0%`, `max = 98.0%` (`n = 31`)
  - `whitbourne`: `min = 0.0%`, `median = 4.0%`, `max = 31.0%` (`n = 31`)
  - Demonstrates genuine coastal-vs-inland divergence across all 31 members, and confirms live that `TCDC` is present in `pgrb2sp25` (`0.25°`).
- **GOES-19 `ABI-L2-ACMF` (`2026-12-24T00:00:20.5Z`, `DQF = 0`):**
  - Both `st-johns` and `whitbourne` decoded as `cloudy` (`status="value"`, `dqf=0`). Nighttime IR `ACMF` flagging `cloudy` over Whitbourne while GEFS `TCDC` showed `median = 4.0%` illustrates why multi-source verification and documented nighttime IR fog/low-cloud ambiguity matter.
- **ECCC HRDPS `TCDC_Sfc` (`2026-12-23T18Z`, `308×311` NL crop = `95,788` cells, `decoder_units_raw = "unknown"`):**
  - `lead = 0`: `min = 0.0%`, `median = 0.0%`, `max = 0.0%`, **`nonzero = 0`** (MSC Datamart publishes all-zero `TCDC_Sfc` at analysis hour, unlike `dynamical.org` Zarr's `NaN` at `lead_time = 0`; do **not** treat `lead = 0` `TCDC_Sfc = 0%` as verified clear sky).
  - `lead = 6` (`00Z`): `min = 0.0%`, `median = 1.0%`, `max = 100.0%`, `nonzero = 56,074`.
  - `lead = 12` (`06Z`): `min = 0.0%`, `median = 1.0%`, `max = 100.0%`, `nonzero = 57,845`.
  - `lead = 24` (`18Z`): `min = 0.0%`, `median = 0.5%`, `max = 100.0%`, `nonzero = 50,326`.
  - `TMP` at `st-johns`: `269.91 K` (`lead=0`), `267.04 K` (`lead=6`), `267.27 K` (`lead=12`), `270.26 K` (`lead=24`).
- **ECCC Hourly Climate `CYYT` (`8403505`, `2026-12-23T03:00Z`):**
  - `temperature_c = -1.8`, `dew_point_c = -3.2`, `relative_humidity_pct = 90`, `visibility_km = 24.1`, `wind_speed_kmh = 28`, `wind_direction_deg = 34`, `station_pressure_kpa = 99.53`.
  - `cloud_oktas = None`, `cloud_category = None` (`is_missing_cloud_or_sky = True` — preserved honestly, never coerced to clear sky).
- **JPL Horizons (`st-johns`, `moon`, `2026-12-24T01:00Z`):**
  - `azimuth_deg = 111.45942`, `altitude_deg = 54.05841`, `apparent_mag = -12.855`, `illumination_pct = 99.9074`.

### Read-only `backtest_year` run on real local `nl-archive`

| Window | Nights | Pairs | Site-nights (truth avail / unavail) | `gefs_31_v4` | `wn3_64_v4` | `hrdps_2p5km_det` |
|---|---:|---:|---|---:|---:|---:|
| `2026-12-20 .. 2026-12-23` (`lead_days=1,3,7,14`) | 4 | 3 | `0 / 20` | 0 scored, 12 `forecast_unavailable` | 0 scored, 12 `forecast_unavailable` | 0 scored, 12 `forecast_unavailable` |
| `2025-12-24 .. 2026-12-23` (`lead_days=1`) | 365 | 3 | `0 / 1,825` | 0 scored, 1,095 `forecast_unavailable` | 0 scored, 1,095 `forecast_unavailable` | 0 scored, 1,095 `forecast_unavailable` |

**Why `0` nights scored yet (honest ADR 0001 verification):** the bounded live `$0` capture fetched runs initialized `2026-12-23T18:00Z` at `received_utc = 2026-12-24T01:00Z`, which is **after** the `2026-12-23T18:00:00Z` causal decision cutoff. `backtest_year` correctly refused to leak post-cutoff data into historical decisions (`missing_truth_coerced = False`, `probability_claim_status = "uncalibrated-withheld"`). Full historical skill scores require running the unattended 365-day backfill and accruing daily `18Z` pre-departure captures.

### Verified WeatherNext 3 `--dry-run` Requester Pays cost quotes (`$0.00` spent)

Computed via `python -B -m avalon.nl_wn3_ingest --dry-run` on 2026-12-24 UTC (`15` runs: 14 past `18Z` × `+1..+24h` + 1 latest `18Z` × `+1..+360h`, `29` outer / `232` inner time blocks, outer spatial shard `[3, 8]`):

| Configuration | Inner chunks | Est. GET ops | Est. transfer (GiB) | Class B ($) | Egress ($) | **Est. total ($)** | vs `$10` cap |
|---|---:|---:|---:|---:|---:|---:|---|
| `6-chunk`, `cloud4` (default) | 5,568 | 5,980 | 5.0903 | `$0.002392` | `$0.610832` | **`$0.613224`** | Pass |
| `5-chunk`, `all8` (NL land-tight) | 9,280 | 9,924 | 8.4832 | `$0.003970` | `$1.017982` | **`$1.021952`** | Pass |
| `6-chunk`, `all8` (full bbox) | 11,136 | 11,780 | 10.1791 | `$0.004712` | `$1.221497` | **`$1.226209`** | Pass |

---

## 4. Synthetic offline verification suites (strictly separated per ADR 0002)

These suites run 100% offline using **synthetic/fixture inputs** (and retained immutable M4/M5/M6 local caches where marked `--require-retained`). They prove pipeline mechanics, causal cutoffs, privacy guards, and regression safety — **not** real-world forecast skill or calibrated trip-success probability.

| Suite | Result | Notes |
|---|---|---|
| M7 Python unit tests (`test_nl_archive`, `test_nl_truth_ingest`, `test_nl_context_ingest`, `test_nl_hrdps_ingest`, `test_nl_gefs_ingest`, `test_nl_wn3_ingest`, `test_sync_manager`, `test_backtest_year`, `test_backfill_nl_year`) | **65 / 65 pass** | Zero network calls (`sys.addaudithook` guard in `test_backfill_nl_year.py`); verifies dry-run, billable gating, cumulative budget enforcement, resumability, failure isolation, and privacy sanitization |
| JS + headless browser suite (`test_nl_sync_island.mjs`, `test_nl_sync_island_browser.mjs`) | **13 / 13 pass** | Phone `320px` + desktop `1366px`, empty/offline gap display, auto-sync controller |
| `python -B -m avalon.v4_replay --require-retained` | **Pass** | `blockedNetworkAttempts = 0`, `providerRequests = 0`, `immutableStores = 1` |
| `python -B -m avalon.m6_trip_verification --require-retained` | **Pass** | `blocked_network_attempts = 0`, `immutable_stores_checked = 3` |
| `python3 -B -m unittest discover -s tests` | **8 / 8 pass** | Repository-level checks |

---

## 5. Open gates & honest limitations

1. **Full 365-day unattended backfill pending:** Only a bounded `$0` live verification snapshot was executed here (`4.44 MiB`). Populating a full year of GOES-19 `ABI-L2-ACMF`, NOAA GEFS v12 31-member cycles, and ECCC HRDPS (from `2026-07-09` forward) requires scheduling unattended execution of `avalon.backfill_nl_year --days 365` (with `--with h5py` or `netCDF4` for GOES-19).
2. **Pre-`2026-07-09` HRDPS historical gap:** `dynamical.org` `eccc-hrdps-forecast` starts `2026-07-09T00:00:00Z`; MSC Datamart retains only ~30 days rolling. Earlier dates remain explicitly marked `hrdps_archive_starts_2026_07_09` unless local CaSPAr files are supplied.
3. **Authorized GCP project & live transport for paid WN3:** Multiple `gcloud` accounts exist on the host, so no paid GCS Requester Pays transfer was executed (`$0.00` spent). An explicit owner-authorized `--gcp-project` and wired GCS `RangeTransport` are required to pull the quoted `$0.61–$1.23` `-2w → +15d` WN3 archive.
4. **HRDPS `TCDC_Sfc` `lead=0` all-zero behavior & `decoder_units_raw="unknown"`:** Observed live on MSC Datamart; treat `lead=0` cloud cover as unverified unless cross-checked with `lead >= 1` or GOES-19/stations.
5. **ECCC station cloud & western-NL IDs:** `CYYT` (`8403505`) returned `cloud_oktas=None` / `cloud_category=None` (visibility/temp/RH/wind present). `CYDF`, `CYJT`, and `CYAY` climate IDs and GHCNh cross-checks remain to be exercised during the full island backfill.
6. **Public-site legal night access & near-field optics:** Backtest decisions assume open site access and weather-only sky bounds (`weather_only_open_sky_assumption = True`); physical public-site night access legality, continuous HRDEM 1 m horizons, and local tree/building obstructions remain unverified outside the retained M4 Avalon cutouts.
7. **Earthdata token (`VNP46A2`, `MOD10C1`) & `STJ` redistribution terms:** NASA Earthdata layers require `EARTHDATA_TOKEN` (not set). NRCan `STJ` magnetometer records remain private/non-redistributed per [ADR 0003](../../decisions/0003-archive-retention.md).
8. **No calibrated trip-success probability:** `probability_claim_status = "uncalibrated-withheld"` remains enforced across all outputs until sufficient real paired observing nights accrue.

---

## 6. GEFS 06 UTC year backfill ([#955](https://github.com/TusharSariya/advancedWeather/issues/955), December 24, 2026)

Total cloud from the 06 UTC run at leads 18 and 24 h (valid 00:00 and 06:00 UTC the next day), all 31 members, `nl-gefs-pgrb2sp25`, runs from 2025-12-24 to 2026-12-24. Anonymous reads, `$0`. The GEFS module was run on its own, not through `backfill_nl_year`, so that fills running in parallel did not share the orchestrator's checkpoint database:

```bash
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m avalon.nl_gefs_ingest --start-utc 2025-12-24T00:00:00Z \
  --end-utc 2026-12-24T12:00:00Z --cycle-hours 6 --leads 18,24 \
  --fields total_cloud_cover --workers 8 --max-bytes 20000000000
```

The recorded run called the same module entry point through a local wrapper that limited the exit-time SQLite WAL checkpoint to the GEFS database. As written, the command above checkpoints every per-source database when it exits.

| Result | Value |
|---|---|
| Runs | 366 of 366, each with both leads (732 slices). No absent runs |
| Members | 731 slices have 31. The 06 UTC run of 2026-07-13 at lead 18 h lacks `gep11`: the source returned HTTP 500 for its byte range. It is stored as missing |
| Existing 18 UTC data | 365 runs, 1,095 rows. Digests of all columns (latest and superseded flags included) and of their blob files are the same before and after |
| Latest flags on new rows | 730 are superseded by the newer 18 UTC run valid at the same time. The 2 rows of the 2026-12-24 run are latest |
| Integrity | SQLite `integrity_check` ok. Archive verification of the GEFS database with blobs: 1,827 slices ok |
| Source comparison | 12 randomly chosen runs (seed 955), one lead each, all 31 members: 226,548 cells decoded separately with `eccodes`, grid positions matched, largest difference 0.0 |
| Download | 13,026,308,411 bytes, 22,692 index and 22,692 range requests |
| Time and memory | 1,349 s, peak resident memory 598 MB |
| Disk | GEFS blobs and database grew by about 11 MB |

Limits:

- **GEFS total cloud here is a 6-hour average, not a value at an instant.** The `0.25°` inventory labels lead 18 h as the `12-18 hour ave fcst` and lead 24 h as `18-24 hour ave fcst`. The existing 18 UTC rows are averages too. [ADR 0004](../../decisions/0004-research-reconstruction-backtest.md) describes forecast and observation as the same two instants, which does not hold for GEFS. Read GEFS scores with this in mind.
- The ingestor does not list an HTTP error status in `errors`: this run reported `status: ok` despite the missing member. It also treats a stored slice with a missing member as complete, so re-running the command does not retry it.
- The reconstruction backtest was not run here.
