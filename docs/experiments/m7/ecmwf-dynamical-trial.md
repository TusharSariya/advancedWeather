# ECMWF IFS and AIFS ensembles from dynamical.org - one-run trial

Trial for [#942](https://github.com/TusharSariya/advancedWeather/issues/942), part of [#940](https://github.com/TusharSariya/advancedWeather/issues/940), run on December 24, 2026. Code: [`nl_ecmwf_ingest.py`](../../../poc/map/server/avalon/nl_ecmwf_ingest.py). Offline tests: [`test_nl_ecmwf_ingest.py`](../../../poc/map/server/avalon/test_nl_ecmwf_ingest.py).

## Result

Both datasets work. One complete run of each was read anonymously into a temporary `NLArchive`, at $0. All five supported fields matched a separate direct read of the source exactly. The live archive was not touched. This says nothing about forecast skill.

| Source id | Dataset | Run | Leads | Members | Store snapshot |
|---|---|---|---|---|---|
| `ecmwf-ifs-ens` | `ecmwf-ifs-ens-forecast-15-day-0-25-degree` 0.1.0 | 2026-12-23 00 UTC | 85, 0 to 360 h | 51 | `S9QN34A9GCPX434DKGZG` |
| `ecmwf-aifs-ens` | `ecmwf-aifs-ens-forecast` 0.1.0 | 2026-12-23 18 UTC | 61, 0 to 360 h | 51 | `XPAN0FMAY64GSPVH36G0` |

The store address, attribution and licence links come from the [STAC catalog](https://stac.dynamical.org/catalog.json) on each open. Stored attribution is the collection's string. The stored licence is `CC-BY-4.0` plus the additional ECMWF Terms of Use, each with its link.

Packages: Python 3.12.13, icechunk 2.6.0, xarray 2026.12.0, zarr 3.5.0, numpy 2.5.5, blosc2 4.18.0, numcodecs 0.18.0. The first three are imported only by the default reader. Importing the module also needs the Avalon server dependencies (FastAPI among them), as `nl_gefs_ingest` does.

## Reproduce

From `poc/map/server`, with an explicit temporary archive:

```sh
uv run --python 3.12 --with 'icechunk>=2' --with xarray --with zarr --with numpy \
  --with blosc2 --with numcodecs --with fastapi \
  python -B -m avalon.nl_ecmwf_ingest --source ecmwf-ifs-ens \
  --archive-dir "$(mktemp -d)" --run-utc 2026-12-23T00:00:00Z
```

Use `--source ecmwf-aifs-ens --run-utc 2026-12-23T18:00:00Z` for AIFS. Add `--fields total_cloud_cover,temperature_2m,dew_point_temperature_2m,u_wind_10m,v_wind_10m` for every field. The store grows upstream, so snapshot ids and byte counts can differ later.

## Measured

How each number was taken:

- **Wire bytes** - server-to-client bytes counted by a local CONNECT proxy, so they include TLS, the STAC documents, Icechunk metadata and coordinates.
- **Data bytes** - `bytes_fetched`, the compressed shard index and inner chunks read from the Zarr shard index.
- **Time** - wall clock around reader creation, `sync_once` and archive writes, excluding package installation. The Mac was also running backfills, so treat it as rough.
- **Memory** - peak resident set size of the process (`ru_maxrss`).
- **Stored** - file sizes after an SQLite checkpoint. "On disk" counts allocated blocks.

MB means 1,000,000 bytes. The tables were measured before a final change to how already stored slices are looked up, which a first ingest does not run. The committed code repeated both single-run cloud trials with the same data bytes and slice counts.

### Total cloud only (default), one run

| | IFS | AIFS |
|---|---|---|
| Wire bytes | 8.00 MB | 4.25 MB |
| Data bytes | 4.48 MB | 2.86 MB |
| Time | 8.7 s (open 4.3, read 2.3) | 7.2 s (open 4.2, read 1.3) |
| Peak memory | 240 MB | 239 MB |
| Slices and blobs | 85 | 61 |
| Blob bytes | 1.32 MB | 0.88 MB |
| SQLite catalog | 0.45 MB | 0.22 MB |
| On disk | 1.96 MB | 1.22 MB |

### All five fields, one run

| | IFS | AIFS |
|---|---|---|
| Wire bytes | 44.89 MB | 29.27 MB |
| Data bytes | 38.02 MB | 25.77 MB |
| Time | 22.7 s | 15.8 s |
| Peak memory | 412 MB | 267 MB |
| Slices | 425 | 305 |
| Blob bytes | 11.84 MB | 8.21 MB |
| SQLite catalog | 1.62 MB | 0.81 MB |
| On disk | 14.95 MB | 9.75 MB |

### Three runs in one process, total cloud (December 20 to 22)

| | IFS (00 UTC) | AIFS (18 UTC) |
|---|---|---|
| Wire bytes | 15.63 MB | 9.52 MB |
| Data bytes | 11.99 MB | 8.09 MB |
| Time | 12.0 s | 11.3 s |
| Peak memory | 251 MB | 215 MB |
| Blob bytes | 3.50 MB | 2.42 MB |
| SQLite catalog | 1.21 MB | 0.51 MB |
| On disk | 6.18 MB | 3.36 MB |

A repeat sync of an archived run used 0 wire bytes and took about 1 s. A forced re-read (`resume=False`) deduplicated all 85 IFS and 61 AIFS slices.

## One-year estimates

These are extrapolations for total cloud only, not measurements. Bytes and storage are the three-run average times the run count. Time is the added time per run between the one-run and three-run trials. They cover December runs on an almost empty archive. Other seasons compress differently and writes may slow as the catalog grows.

| | IFS daily | AIFS daily, 18 UTC | AIFS, four runs a day |
|---|---|---|---|
| Runs | 365 | 365 | 1,460 |
| Slices | 31,025 | 22,265 | 89,060 |
| Download (data bytes) | 1.46 GB | 0.98 GB | 3.94 GB |
| Blob bytes | 0.43 GB | 0.29 GB | 1.18 GB |
| SQLite catalog | 0.15 GB | 0.06 GB | 0.25 GB |
| On disk | 0.75 GB | 0.41 GB | 1.64 GB |
| Time | about 10 min | about 12 min | about 50 min |

Catalog and coordinate reads add a few MB per process (3.5 MB for IFS, 1.4 MB for AIFS), not per run. `max_bytes` bounds data bytes only.

## Cost of one slice per lead

The IFS run writes 85 blobs averaging 15.6 kB and about 5 kB of catalog per slice. Block allocation puts 1.96 MB on disk for 1.78 MB of file content. This is manageable for writing and storage. Reading is the open question: the shared archive query reads every catalog row for a source and field before filtering by valid time, so point and V4 lookups grow with the archive (about 89,000 rows per field after a year of four AIFS runs a day). That latency was not measured. The ingestor asks once per run and field to avoid multiplying it.

## Value checks

A separate script opened each store without the ingestor, selected by coordinate labels, and compared against the archived arrays.

| Check | Result |
|---|---|
| Values, five fields, every lead, member and cell | Exact for both datasets. Shape `(leads, 51, 21, 29)` |
| Orientation | Source latitude runs 90 to -90. Archive is ascending and equals the flipped direct read |
| Point reader at the public St. John's anchor | Equals nearest-cell selection on the source for all 85 and 61 steps |
| Units | `percent` to `%` unchanged. `degree_Celsius` to `K` by adding 273.15. `m s-1` renamed `m/s` |
| Masks | Identical. These runs had no missing values, so masking with data present was tested synthetically |
| Times and roles | `release_utc` equals `received_utc`, source `received_utc_fallback`. IFS 00 UTC is `latest_valid`, AIFS 18 UTC is `both` |

Percent is the unit `nl_gefs_ingest` stores for `total_cloud_cover`, and kelvin for `temperature_2m`. Wind fields use the GEFS names `u_wind_10m` and `v_wind_10m`.

Real negative cases:

- A future run returned the gap `run_absent`.
- The IFS 2025-10-01 run, inside the upstream cloud outage, returned 85 `lead_unpublished` gaps and stored nothing.
- A 1,000-byte limit stopped before reading data.
- The V4 builder on the trial archives reported `partial` (no viewing direction was supplied) with 51 complete members, and `unavailable` for a decision cutoff before receipt.

## Acceptance checks

| Check | Result |
|---|---|
| Report covers the trial | This page |
| New tests offline without optional packages | 13 passed, synthetic fixtures, network blocked by an audit hook |
| `test_nl_archive.py` | 19 passed |
| `test_nl_gefs_ingest.py` | 10 passed |
| `v4_replay --require-retained` | `blockedNetworkAttempts` 0, `immutableStores` 1 |
| `git diff --check` | Clean |

Synthetic tests cover the missing package, absent run, partly published run then completed retry, one member all missing, identical re-fetch, changed-value conflict, unit mismatch, read failure, byte limit and a 51-member V4 decision.

Trial downloads totalled about 389 MB through the proxy, plus an unmetered first probe and memory diagnostics estimated under 50 MB. The limit was 3 GB.

## Findings and limitations

- **AIFS cloud can exceed 100%.** 2 of 1,894,599 values in the trial run are 100.5. They are stored as published. The existing V4 rule marks an affected member, site and hour `impossible`. Whether to clip is undecided.
- **Sparse steps.** The shared event-success adapter treats each valid time as one hour. With 3-hourly or 6-hourly steps, the time between them has no coverage.
- **IFS is not a departure snapshot.** A query restricted to `departure_18z` will not see the 00 UTC IFS run.
- **Backfill is not causal.** `received_utc` is the fill time, so strict replay excludes backfilled runs ([ADR 0001](../../decisions/0001-forecast-availability.md), [#947](https://github.com/TusharSariya/advancedWeather/issues/947)).
- **Partial members.** A run under 48 hours old with missing members is re-read, and newly filled values are appended as `r2`, `r3`. After 48 hours a stored slice is final. Live partial publication was not observed.
- **Duplicated V4 builder.** The GEFS builder hard-codes 31 members, so this module carries its own 51-member copy of the aggregation and reuses only the frame rules. A shared builder would need edits outside this issue. No 31-member or 64-member assumption was found in the archive, and 51 members passed the shared event and decision code.
- **Not verified** - runs older than those listed apart from the outage check, seasonal variation, upstream reprocessing and year-scale write or query speed.
