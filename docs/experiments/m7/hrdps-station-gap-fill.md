# HRDPS and station gap fill

Issue [#957](https://github.com/TusharSariya/advancedWeather/issues/957), parent [#940](https://github.com/TusharSariya/advancedWeather/issues/940). Run 2026-12-24 UTC against the live archive with the merged code at `f23c4cb4`. Anonymous public reads, $0. No code changes. The reconstruction backtest was not run.

## Result

| Gap | Expected | Archived | Still missing |
|---|---:|---:|---|
| HRDPS runs, 2026-07-09T00Z to 2026-11-24T18Z, leads 0 to 24 | 556 runs | 556 runs, each with all 25 leads of cloud, temperature and wind speed | None |
| CYYT hourly reports, 2026-11-16T04Z to 2026-11-24T04Z | 193 hours | 193 | None |
| CYQX hourly reports, same window | 193 hours | 192 | 2026-11-23T05Z |

- **CYQX 2026-11-23T05Z:** a separate direct request to the provider also returned the hours on both sides and not this one.
- **Window:** the issue gives 03Z and 05Z. Those two hours were already archived, so the missing hours were 04Z to 04Z.
- **HRDPS count:** 555 runs were absent before 2026-11-24T18Z. That run was already archived in part from MSC Datamart, and the fill added its 41 missing slices of cloud, temperature and wind speed.
- **Not in this dataset:** `relative_humidity_2m`, `wind_u_10m` and `wind_v_10m` were reported missing for every run fetched.
- **Lead 0 cloud:** all 555 new lead-0 cloud slices have no valid cell. None reads as 0%.
- **Ingest summaries:** the main HRDPS pass ended `ok` with no errors and no coverage gaps. The station pass ended `partial` because three default stations (CYDF, CYJT, CYAY) have no verified climate identifier. They were not part of this gap.

## Commands

From the repository root, default archive directory.

```bash
PYTHONPATH=poc/map/server:. uv run --python 3.13 --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m avalon.nl_truth_ingest --sources eccc-climate-hourly \
  --start-utc 2026-11-16T00:00:00Z --end-utc 2026-11-24T08:00:00Z

PYTHONPATH=poc/map/server:. uv run --python 3.13 --with fastapi --with httpx --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  --with dynamical-catalog==1.1.1 --with icechunk==2.6.0 --with xarray==2026.12.0 \
  --with zarr==3.5.0 --with numpy==2.5.5 \
  python -B -m avalon.nl_hrdps_ingest --backend dynamical \
  --start-utc 2026-07-09T00:00:00Z --end-utc 2026-11-24T18:00:00Z --lead-hours 0-24
```

The HRDPS range was first run for 2026-07-09T00Z and 06Z only and checked, then run in full. One process was used: each process reads the checkpoint's completed-run list once and then replaces the whole list, so parallel processes would drop each other's entries.

## Existing records

Digests cover every column of every existing row except the `superseded` and `is_latest_for_valid` flags, which were compared row by row.

| Database, table | Rows before | Digest before and after | Removed, changed or reflagged | Rows added |
|---|---:|---|---:|---:|
| `eccc-hrdps` grid slices | 11,860 | `325e0926e14d50ed` | 0 | 41,666 |
| `eccc-hrdps` JSON records | 2 | `38edb36395a33625` | 0 | 2 |
| `eccc-climate-hourly` JSON records | 16,972 | `3abd002b3fb106db` | 0 | 385 |

- The two added HRDPS JSON records are grid geometry, one for each ingest invocation.
- New runs are older than the ones already archived, so rows at shared valid times were inserted as superseded. No existing flag changed.
- The one checkpoint row in each database was updated, as designed. The station checkpoint moved from `error` (the earlier conflict) to `partial` (the three stations above) and gained one completed window per station.

## Verification

- **Integrity:** `verify_integrity(check_blobs=True)`, restricted to these two databases, passed on 53,526 grid slices and 17,361 JSON records. The other sources were being written by other work and were not checked.
- **HRDPS against the source:** a separate script read the dataset by time label and compared whole grids for 14 new runs: the two trial runs and 12 drawn with seed 957.

| Field | Slices | Cells | Largest difference | Storage half-step | Missing-mask mismatches |
|---|---:|---:|---:|---:|---:|
| Total cloud (%) | 350 | 33,525,800 | 0.25 | 0.25 | 0 |
| Temperature (K) | 350 | 33,525,800 | 0.00501 | 0.005 | 0 |
| Wind speed (m/s) | 350 | 33,525,800 | 0.00500 | 0.005 | 0 |

The 12 drawn runs: 07-16T06, 08-05T18, 08-24T18, 08-29T06, 08-29T12, 09-03T06, 09-16T06, 10-11T00, 10-24T00, 11-03T12, 11-04T18 and 11-18T00.

- **Stations against the provider:** temperature, dew point, humidity, station pressure and visibility for all 385 gap hours were compared with a new direct request: 1,925 values, 0 mismatches.

## Measured cost

| | HRDPS full pass | HRDPS two-run check | Station pass |
|---|---:|---:|---:|
| Runs or rows | 554 runs | 2 runs | 385 rows |
| Downloaded from the data host | 10.68 GB | 49.8 MB | 62 kB |
| Elapsed | 39 min 47 s | 59 s | 2.7 s |
| Peak resident memory | 609 MB | 463 MB | 157 MB |

- Downloads are bytes received through a local counting relay, TLS overhead included. The verification reads were not metered.
- Disk used: 2.16 GB of HRDPS blobs and 81 MB of catalog growth; under 3 MB for stations.
- Lowest free disk seen was about 48 GB (other fills were writing at the same time).

## Limits and concerns

- **Strict replay excludes these runs.** Their receipt time is the download time, as described in the [one-run trial](hrdps-dynamical-trial.md) and [ADR 0001](../../decisions/0001-forecast-availability.md). Scoring from July 9 needs a retrospective mode that is labelled as such.
- **Receipt time is early by up to 40 minutes.** The ingestor stamps every slice of a pass with the pass start time, not the time each run arrived. It does not affect decisions made before the fill.
- **The 2026-11-24T18Z run mixes two providers.** It has Datamart and dynamical.org slices under one revision; each slice records its backend. Its dynamical slices match the source. Its Datamart slices differ from dynamical.org by at most 0.04 K and 0.12 m/s.
- **Outside this window:** run 2026-12-23T18Z holds only leads 0, 6, 12 and 24 (an earlier bounded capture), and resume skips it because it is marked complete. Datamart runs can hold 0% cloud at lead 0, which the trial report says not to treat as clear sky.
- **Station request windows are read as station local time** by the provider, so a UTC window is shifted by about 3.5 hours at both ends. The window used here was wider than the gap for that reason. A tight window would leave hours unfetched and still be marked complete.
- Only 14 of the 555 new HRDPS runs were compared with the source. The rest were checked for lead count, units, quality flags and blob integrity.
