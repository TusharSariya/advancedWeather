# ECMWF IFS and AIFS ensembles - one-year backfill and refresh check

Work for [#946](https://github.com/TusharSariya/advancedWeather/issues/946), part of [#940](https://github.com/TusharSariya/advancedWeather/issues/940), run on December 24, 2026 against the live local archive at base `f23c4cb4`. It follows the [one-run trial](ecmwf-dynamical-trial.md). No code changed. This says nothing about forecast skill.

## Result

Every expected run of the year is archived, with no gaps. An app start fetched the newer runs without a manual ingest command. The strict backtest scores 0 of 365 nights, as expected for backfilled runs.

| | IFS | AIFS |
|---|---|---|
| Archive source id | `ecmwf-ifs-ens` | `ecmwf-aifs-ens` |
| Backfilled cycle | 00 UTC | 06 UTC ([owner decision](https://github.com/TusharSariya/advancedWeather/issues/946)) |
| Window | 2025-12-24 to 2026-12-23 | 2025-12-24 to 2026-12-23 |
| Expected runs, archived | 365, 365 | 365, 365 |
| Gaps and errors | none | none |
| Runs added by the app refresh | 1 (December 24, 00 UTC) | 6 (December 22 18 UTC to December 24 06 UTC, other than the backfilled runs) |
| Runs, slices in the archive | 366, 31,110 | 371, 22,631 |
| Leads per run | 85, 0 to 360 h | 61, 0 to 360 h |
| Members per slice | 51, none missing | 51, none missing |
| Newest complete run | 2026-12-24 00 UTC, to 360 h | 2026-12-24 06 UTC, to 360 h |
| Field | `total_cloud_cover`, `%` | `total_cloud_cover`, `%` |

Before the run the archive had no ECMWF database and 50 GB of disk was free. The backfill dry run listed both sources as planned and wrote nothing.

## How it was run

Two processes ran in parallel, one per source, through the ECMWF module with `--workers 4`. With a single field, that setting reads nothing in parallel, so each source ran one run at a time.

```sh
python -B -m avalon.nl_ecmwf_ingest --source ecmwf-ifs-ens \
  --start-utc 2025-12-24T00:00:00Z --end-utc 2026-12-23T23:59:00Z --workers 4
python -B -m avalon.nl_ecmwf_ingest --source ecmwf-aifs-ens --cycle-hours 6 \
  --start-utc 2025-12-24T00:00:00Z --end-utc 2026-12-23T23:59:00Z --workers 4
```

Packages and `PYTHONPATH` were as in the [M7 reproduce section](README.md), on Python 3.13. One run of each was ingested and checked before the full year.

**One departure from the plain command.** Closing an `NLArchive` opened for writing checkpoints every per-source database, including ones other processes were filling. A launcher outside the repository ran the unchanged module with the sync manager's archive class, which checkpoints only what it wrote:

```python
from avalon import nl_ecmwf_ingest as ingest
from avalon.sync_manager import _SyncWriteArchive
ingest.NLArchive = _SyncWriteArchive
raise SystemExit(ingest.main(sys.argv[1:]))
```

## Automatic refresh

Both backfills stopped at December 23 so that newer runs existed. A second launcher, also outside the repository, started the unchanged app (`create_app`) on port 8794 with auto sync on and a source registry holding only `nl-ecmwf-ifs` and `nl-ecmwf-aifs`:

```python
registry = SourceRegistry([DEFAULT_REGISTRY.get("nl-ecmwf-ifs"), DEFAULT_REGISTRY.get("nl-ecmwf-aifs")])
manager = SyncManager(auto_sync=True, offline_mode=False, registry=registry)
uvicorn.run(create_app(sync_manager=manager), host="127.0.0.1", port=8794)
```

| Check | Evidence |
|---|---|
| Before start, 17:24 UTC | Newest runs were December 23 00 UTC (IFS) and 06 UTC (AIFS) |
| Server start, no request sent | Refresh began 17:24:35 UTC. All seven new runs were received between 17:24:43 and 17:24:50 UTC |
| Records added | IFS 85, AIFS 366. Data bytes 4.24 MB and 16.80 MB |
| AIFS December 24 12 UTC | `run_absent`, not yet published. The checkpoint reads `partial` for it |
| Page load in headless Chrome | The page sent `POST /avalon/sync/refresh` with `force: false`. The two sources were queued, the six-hour debounce held and no rows changed |
| Source cards | Both "Up to date". IFS latest run December 23 20:30 NST, AIFS December 24 02:30 NST |
| Point cards at the public St. John's anchor | Both available with 51/51 members, from those runs |

**Exercised:** the server-start refresh path, the page's on-load request, the status and inspect routes and both kinds of panel card.

**Not exercised:** a refresh with every registered source, a refresh started by the page load itself (the server start had already fetched everything), the Refresh Free button, the six-hour repeat and a partly published run.

## Verification

A read-only script compared counts from the two SQLite files, decoded every stored slice and then read the sources again without the ingestor, selecting by coordinate labels.

| Check | IFS | AIFS |
|---|---|---|
| Sampled runs (seeded random) | 12 | 12 |
| Slices, values compared | 1,020 slices, 31,680,180 values | 732 slices, 22,735,188 values |
| Mismatches | 0 | 0 |
| Source snapshot | `S9QN34A9GCPX434DKGZG` | `XPAN0FMAY64GSPVH36G0` |
| Stored values, missing | 966,245,490, none | 702,896,229, none |
| Range | 0 to 100.5 | 0 to 100.5 |
| Values above 100 | 101,132 (0.010 %) in 39 runs | 158,835 (0.023 %) in 62 runs |
| Revisions | all `r1` | all `r1` |

`verify_integrity(check_blobs=True)` passed for both databases, 53,741 slices, on a copy holding only the two ECMWF catalogs and their blobs.

**Values above 100 % occur in IFS as well as AIFS.** The trial had recorded them for AIFS only. They are stored as published. The V4 rule marks an affected member, site and hour `impossible`. Whether to clip is still undecided.

## Measured cost

$0. Wire bytes are server-to-client bytes counted by a local CONNECT proxy. Data bytes are the compressed shard indexes and chunks reported by the ingestor. MB is 1,000,000 bytes.

| | IFS | AIFS |
|---|---|---|
| Data bytes, year | 1,662.8 MB | 1,451.1 MB |
| Wire bytes, year | 1,691.3 MB | 1,463.8 MB |
| Time | 663 s | 834 s |
| Peak memory | 355 MB | 488 MB |
| Blob files on disk | 559.1 MB | 489.8 MB |
| SQLite database | 138.8 MB | 99.6 MB |

Refresh and value checks added 131 MB of wire bytes, for 3.29 GB in total. Stored ECMWF data takes 1.29 GB on disk, including the refreshed runs. Other fills were running on the same machine, so times are rough.

Against the estimate shown before the start: IFS download 1.66 GB against 1.5 GB, AIFS 1.45 GB against 1.0 GB and disk 1.29 GB against 1.2 GB. The AIFS estimate was extrapolated from 18 UTC runs of December 20 to 22 and the year was fetched at 06 UTC.

## Strict backtest

`python -B -m avalon.backtest_year --start-date 2025-12-24 --end-date 2026-12-23 --json`, read-only.

| Model | Lead days | Nights with a forecast |
|---|---|---|
| IFS | 1, 3, 7, 14 | 0 of 365 |
| AIFS | 1, 3, 7, 14 | 0 of 365 |
| GEFS, WeatherNext 3 | 1, 3, 7, 14 | 0 of 365 |
| HRDPS | 1, 3 | 0 of 365 |

All 365 nights have no forecast. Each ensemble has 1,095 pair-nights per lead day and no samples. Observations were available for 1,815 of 1,825 site-nights. The cause is the receipt time: every ECMWF slice was received on December 24, 2026, after the 18:00 UTC cutoff of every night scored ([ADR 0001](../../decisions/0001-forecast-availability.md)). The reconstruction backtest of [ADR 0004](../../decisions/0004-research-reconstruction-backtest.md) was not run.

The first attempt, on the live archive, failed with `sqlite3.DatabaseError: database disk image is malformed` while other fills were writing. The read-only mode opens SQLite with `immutable=1`, which assumes no writer. The run reported here used a temporary snapshot taken with SQLite `.backup` plus cloned blobs. Every snapshot database passed `PRAGMA quick_check`. The snapshot was then deleted. It took 48 minutes.

## Limitations and follow-ups

- **06 UTC against code and documents that say 18 UTC.** The source registry still backfills AIFS at 18 UTC, so `backfill_nl_year` would add a second year of AIFS runs. The [M7 README](README.md) and ADR 0004 also describe 18 UTC.
- **Later-delay sensitivity.** With ADR 0004's 10 h delay a 06 UTC run is usable at 18:00 UTC. With the 13 h later delay it is not, and the previous day's run would be used.
- **Read speed.** A year-long strict run took 48 minutes. The trial had flagged that archive queries read every row of a source and field. The cause was not profiled here.
- **Writers and readers.** Running a read-only backtest during a fill can fail as above.
- **Not verified** - 353 of the 365 backfilled runs per source were not compared with the source. Stored values were not compared with observations.
