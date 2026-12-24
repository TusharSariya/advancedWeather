# HRDPS from dynamical.org: one-run trial

Issue [#939](https://github.com/TusharSariya/advancedWeather/issues/939), parent [#900](https://github.com/TusharSariya/advancedWeather/issues/900). Measured 2026-12-24 UTC. Cost: $0, anonymous public reads. All trial data went to temporary archives; the live archive was not touched.

## Result

The path works after the fixes below. Run `2026-09-01T00:00Z`, leads 0 to 24, stored 75 slices with no errors: total cloud, 2 m temperature and 10 m wind speed. Filling `2026-07-09T00:00Z` to `2026-11-23T18:00Z` (552 runs) should take roughly 12 GB of downloads, 2.3 GB of disk and 2 to 5 hours.

Two things to settle before the fill:

1. **Backfilled runs are invisible to the causal backtest.** Their receipt time is the download time, because the dataset gives no release time. A query for the trial run with a `2026-09-01T18:00Z` decision cutoff returned 0 points. That follows [ADR 0001](../../decisions/0001-forecast-availability.md). The fill supports later review of the forecasts, not a historical-decision score.
2. **Humidity and wind components are not in the dataset.** `relative_humidity_2m`, `wind_u_10m` and `wind_v_10m` are reported as missing, and the run is still marked complete. If humidity is wanted later, completed runs need `--no-resume` to be fetched again.

Humidity could be calculated from the published temperature and dew point. It is left missing because that would be an app calculation needing its own method and label under [ADR 0002](../../decisions/0002-provider-fidelity.md), and nothing outside the ingestor reads HRDPS humidity today.

## What was wrong

The default loader could not have filled this period even with the packages installed.

| Problem | Before | Now |
|---|---|---|
| Wind speed | Derived from u/v, which the dataset lacks, so always missing | Read from the published `wind_speed_10m` |
| Temperature | Published in `degree_Celsius`, rejected as an unsupported unit | Converted to kelvin; source unit recorded |
| Row order | Dataset rows run north to south, Datamart GRIB2 south to north, yet both share one geometry record. Point lookups could have read a mirrored row. | Rows are flipped to south to north |
| Read size | Whole Canadian grid, read again for each lead | Newfoundland window, one read per variable for all leads |
| Opening | Once per run | Once per sync |
| Missing packages | Same error for every run | One warning and one error before fetching; other backends proceed |
| Absent or empty run | Error, or all-missing slices stored | Coverage gap `dynamical_run_absent`, nothing stored, retried later |

`ingested_forecast_length` is empty for all 674 runs in the dataset, so it cannot be used to tell whether a run is complete. A run counts as empty when every requested value is missing, ignoring cloud at lead 0.

## Commands

From the repository root. `--archive-dir` keeps the trial away from the live archive.

```bash
PYTHONPATH=poc/map/server:. uv run --python 3.13 --with fastapi --with httpx --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  --with dynamical-catalog==1.1.1 --with icechunk==2.6.0 --with xarray==2026.12.0 \
  --with zarr==3.5.0 --with numpy==2.5.5 \
  python -B -m avalon.nl_hrdps_ingest --archive-dir "$(mktemp -d)/nl-archive" --backend dynamical \
  --start-utc 2026-09-01T00:00:00Z --end-utc 2026-09-01T00:00:00Z --lead-hours 0-24
```

The full fill uses the same command with `--start-utc 2026-07-09T00:00:00Z --end-utc 2026-11-23T18:00:00Z` and the live archive directory. It needs separate owner approval.

Also installed: blosc2 4.18.0, numcodecs 0.18.0, eccodes 2.51.0, pandas 3.0.3. `dynamical-catalog` needs Python 3.12 or later and looks up the repository address from STAC on each open.

## Measurements

| Window, leads 0 to 24 | Runs | S3 download | Elapsed | Peak memory |
|---|---:|---:|---:|---:|
| 2026-09-01T00Z, first attempt | 1 | 34.5 MB | 58.3 s | 864 MB |
| 2026-10-10 to 10-11 | 8 | 179.6 MB | 71.4 s | 1,561 MB |
| 2026-07-20 | 4 | 96.4 MB | 134.3 s | 1,326 MB |
| 2026-09-01T00Z, final code | 1 | 34.5 MB | 11.7 s | 465 MB |
| 2026-11-10 to 11-14 | 20 | 404.6 MB | 228.7 s | 424 MB |

- **Download:** bytes received from the dataset's S3 host through a local relay, TLS overhead included. Opening the dataset and reading its coordinates accounts for the higher one-run figure.
- **Elapsed and memory:** `/usr/bin/time -l` around the Python process (MB = 10^6 bytes). Other backfills were using the same machine and network.
- **Memory fix:** the first three windows predate it. Each slice held its own copy of the coordinate lists; a run now shares one. Memory sampled every fourth run stayed between 270 and 364 MiB over 20 runs, with no upward trend.
- **Storage:** the final one-run archive holds 4,006,591 bytes of slices, or 4,797,517 bytes including geometry and catalog. The 33 runs in the trial archives use 134.6 MB, or 140.5 MB as allocated on disk.

### Estimate for all 552 runs

These are extrapolations, not measurements.

| Quantity | Basis | Estimate |
|---|---|---:|
| Download | 21.3 MB per run, mean of the 32 runs in the multi-run windows | 11.7 GB |
| Disk | 4.26 MB per run allocated, 33 runs | 2.3 GB |
| Time | 8.9, 11.4 and 33.6 s per run in the three windows | 1.4 to 5.1 h, about 1.8 h at the 20-run rate |
| Peak memory | Flat over 20 runs | About 0.5 GB |

All 552 runs are indexed at regular 6-hour steps. Whether each one holds data was not checked.

## Value checks

**Against the source, run 2026-09-01T00Z.** A separate script read the dataset by time label and compared all 95,788 cells at all 25 leads.

| Field | Largest difference | Storage half-step |
|---|---:|---:|
| Total cloud (%) | 0.25 | 0.25 |
| Temperature (K) | 0.00501 | 0.005 |
| Wind speed (m/s) | 0.005 | 0.005 |

- Missing-value masks were identical. Cloud at lead 0 is missing in every cell and reads back as `None`, not 0.
- Cloud, temperature and wind at St. John's, Gander, Corner Brook and Port aux Basques were read through the normal point reader at leads 0, 1, 6 and 12. Each matched the nearest source cell found separately from the source coordinates, with the same valid time. Example: St. John's cloud at 12:00Z is 27.0% stored and 27.25% in the source.

**Against MSC Datamart, run 2026-12-20T00Z, leads 0, 1, 6, 12 and 24.** Both sources gave the same 308 x 311 cells, with coordinates within 0.00001 degrees. Differences are between stored values, dynamical.org minus Datamart.

| Field | Largest difference | Mean difference by lead |
|---|---:|---:|
| Total cloud, leads 1 to 24 (%) | 0.5 | -0.0001 to 0.0005 |
| Temperature (K) | 0.07 | -0.0011 to -0.0005 |
| Wind speed (m/s) | 0.12 | -0.0001 to 0.0001 |

The small differences are consistent with the value rounding dynamical.org documents plus our storage rounding; the cause was not isolated. At lead 0 the sources disagree: Datamart has 0% cloud everywhere and dynamical.org has no value. Neither is treated as correct here.

## Limits

- Direct source and Datamart comparisons cover one run each. Other downloaded runs were checked only for errors, units and physical range.
- A run with some missing leads is stored with those slices flagged `all_missing` and marked complete. None was seen in the 34 distinct runs read.
- A dataset outage would still produce an error for each affected run. Those runs stay incomplete and are retried on the next sync.
- The offline tests use a synthetic dataset with the published names, units and row order, not provider data.
