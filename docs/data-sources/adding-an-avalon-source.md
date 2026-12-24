# Add a free ensemble to the Avalon archive

This covers the Island of Newfoundland archive: backfill, app-open refresh, point lookup, the archive panel and the backtest. Follow [source intake](README.md) first. Paid sources need their own owner-approved spending gate and are refused otherwise.

You write one module and one registry entry in `poc/map/server/avalon/`.

## 1. The module

It exposes `sync_once` and writes `(members, lat, lon)` slices with `NLArchive.put_grid_slice`:

```python
def sync_once(archive, *, start_utc, end_utc, now_utc, resume=True, max_workers=1):
    ...
    return {"status": "ok", "slices_written": written, "errors": []}
```

- Keep missing members and cells as `NaN`. Store run, release, receipt and valid times separately.
- Skip slices already stored, and read incomplete recent runs again.
- Report a run or step the provider has not published as a gap. Put read failures in `errors`. A refresh whose newest run is not out yet can return `"status": "not_published"` with a `note`; the app shows it as waiting and retries after 15 minutes.
- Import optional packages inside the function or reader, never at the top of the module, and name them in the error.
- Take a fake reader as an argument so tests need no network.

[`nl_ecmwf_ingest.py`](../../poc/map/server/avalon/nl_ecmwf_ingest.py) is a full example.

## 2. The registry entry

Add it to `DEFAULT_REGISTRY` in [`source_registry.py`](../../poc/map/server/avalon/source_registry.py):

```python
ensemble_source(
    id="nl-myens",              # app sync id
    backfill_id="myens",        # --sources name and point-reading key
    module="nl_myens_ingest",
    source_id="my-ens",         # archive source id
    label="My ensemble",
    description="My 51-member ensemble",
    member_count=51,
    attribution="...",
    licence="...",
    cadence_seconds=6 * 60 * 60,
    cadence_label="6 h",
    backtest_scenarios="build_v4_scenarios_from_myens_archive",  # leave out for no backtest
),
```

Optional arguments:

| Argument | Use |
|---|---|
| `backfill_kwargs`, `refresh_kwargs` | Fixed ingestor arguments, for example `source_id` when one module serves two sources. |
| `backfill_function` | Backfill calls this instead of `sync_once`. |
| `refresh_lookback_hours` | Refresh window, 24 by default. Make it at least the publication delay plus one run interval. |
| `refresh_catch_up_days` | After days away, also fetch from the newest stored run, up to this many days. Off by default. It needs a sync checkpoint with `last_run_utc` for `source_id`. |

The scenario builder has the arguments listed in `BacktestSpec`. A 51-member source with only total cloud can reuse `build_v4_scenarios_from_ecmwf_archive`. Other member counts need their own builder.

## 3. The test to copy

Copy [`test_synthetic_ensemble_integration.py`](../../poc/map/server/avalon/test_synthetic_ensemble_integration.py). It runs one entry through backfill, refresh, lookup, panel payload and backtest, then checks that missing data shows as unavailable and never as 0% cloud. Run it from the repository root:

```sh
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest poc/map/server/avalon/test_synthetic_ensemble_integration.py
```

Check the plan for your source. It makes no requests and writes nothing:

```sh
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m avalon.backfill_nl_year --dry-run --sources ecmwf-ifs,ecmwf-aifs
```

## Checklist

- [ ] Source terms, attribution and cost are recorded in [`sources.csv`](../research/sources.csv) and the [ADR 0003 licence table](../decisions/0003-archive-retention.md), with dates.
- [ ] Module and registry entry added. Attribution and licence in the entry match the module.
- [ ] Copied integration test passes offline.
- [ ] Tests cover a half-published run, an unreachable provider, a missing package and missing members.
- [ ] Tests that list every default source are updated: `test_source_registry.py`, `test_backfill_nl_year.py` (resume test), `test_sync_manager.py` (two tests give every source a stub adapter), `test_backtest_year.py` (default models) and `test_nl_sync_island_browser.mjs` (card counts).
- [ ] Steps coarser than hourly are checked against the 01:00 to 05:00 UTC backtest window.
- [ ] One small live run into a `mktemp -d` archive is compared with the provider's values.
