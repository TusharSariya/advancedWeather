# M6.2.6 · Plan aurora around forecast validity

December 23, 2026 · [Issue #833](https://github.com/TusharSariya/advancedWeather/issues/833) · [Parent #818](https://github.com/TusharSariya/advancedWeather/issues/818) · [Upstream M6.2.1 (#827)](https://github.com/TusharSariya/advancedWeather/issues/827) · [Downstream M6.5.3 (#844)](https://github.com/TusharSariya/advancedWeather/issues/844) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `81ff2dff58d7a4ca3a9ab9ca683a53656a1c950f` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.2.6 implements an `EventAdapter` plugin (`avalon-aurora-adapter/v1`, `category: "aurora"`) for [`event_index.py`](../../../../../poc/map/server/avalon/event_index.py) without modifying `event_index.py`, reusing [`aurora_geometry.py`](../../../../../poc/map/server/avalon/aurora_geometry.py) and NOAA SWPC OVATION forecast-validity semantics from [`28-aurora-lead`](../../../28-aurora-lead/README.md), [`29-aurora-sightline`](../../../29-aurora-sightline/README.md), and [`source-ovation`](../../../source-ovation/README.md).

Core guarantees enforced (ADR 0001, ADR 0002, issue #833):

- **Setup-time vs. forecast-support gate:** Compares `arrival_plus_setup_utc` against OVATION `forecast_target_utc` (plus optional explicit non-negative `tolerance_minutes`, default `0.0`). An edition targeting `22:00 UTC` **cannot** support a `23:10 UTC` setup (`supports_setup: False`, `forecast_support_status: "unsupported_beyond_forecast_target"`) without applicable newer evidence received by `decision_cutoff_utc`. Always exposes `next_update_utc` and `next_update_local` (`America/St_Johns`) from the edition's production cadence (`edition_cadence_estimate_not_sla`).
- **Native zero strictly distinct from missing:** Valid OVATION `0` keeps `ovation_probability_pct: 0`, `value_status: "native_zero"`, `available: True`. Missing, stale, expired, corrupt, or invalid cells keep `ovation_probability_pct: None`, matching `value_status`, and `available: False`. Enforced in both `ovation_reading_from_raw()` and `SiteOvationReading.__post_init__()`.
- **Height-dependent viewing sectors:** Projects geographic cell centres at assumed `110 km` (green, OI 557.7 nm) and `250 km` (red, OI 630.0 nm) emission heights using `aurora_geometry.altitude_deg()`. Rejects magnetic coordinates and never borrows readings or horizon profiles across sites.
- **Provider attribution & no trip-success claims:** Attributes percentages strictly as `noaa_swpc_ovation_probability_pct` (NOAA SWPC model aurora-oval probability), never as calibrated local observing success (`probability_claim_status: "uncalibrated-withheld"`, `observing_outcomes: {"visual": "unknown", "camera": "unknown", "telescope": "unknown"}`).
- **ADR 0001 cutoff & ADR 0002 no silent fallback:** Excludes editions received or released after `decision_cutoff_utc`, rejects `release_utc > received_utc` and `observation_utc > received_utc`, enforces one `evidence_kind` per adapter instance, rejects private coordinate keys and unregistered sites, and never falls back to synthetic fixtures or older editions when the latest pre-cutoff edition is expired or stale.

## Artifacts

- Adapter plugin: [`aurora_adapter.py`](../../../../../poc/map/server/avalon/aurora_adapter.py)
- Regression test suite: [`test_aurora_adapter.py`](../../../../../poc/map/server/avalon/test_aurora_adapter.py)
- Experiment report: `docs/experiments/m6/2/6/README.md` (this file)
- Existing modules left untouched: [`event_index.py`](../../../../../poc/map/server/avalon/event_index.py), [`aurora_geometry.py`](../../../../../poc/map/server/avalon/aurora_geometry.py), [`event_catalogue.py`](../../../../../poc/map/server/avalon/event_catalogue.py)

## Inputs and evidence classification

| Input | Evidence kind | Dates (UTC) | Sites | Purpose |
|---|---|---|---|---|
| `build_replay_aurora_fixture()` — `sim-ov-20261223-2200` | `simulation` | obs `2026-12-23T20:50:00Z`, target `2026-12-23T22:00:00Z`, rec `2026-12-23T20:58:00Z` | `st-johns` (`0` / `native_zero`), `whitbourne` (`None` / `missing`) | Verifies `22:00 UTC` cannot support `23:10 UTC` setup and native zero stays distinct from missing |
| `build_replay_aurora_fixture()` — `sim-ov-20261223-2315` | `simulation` | obs `2026-12-23T21:00:00Z`, target `2026-12-23T23:15:00Z`, rec `2026-12-23T21:05:00Z` | `st-johns` (`35` / `positive`), `whitbourne` (`0` / `native_zero`) | Verifies late receipt excluded at `21:00Z` cutoff and eligible at `21:10Z` reassessment |
| Local retained cache (`m4-cache.sqlite`) — `retained-fec77a8cf7e4` | `retained` | obs `2026-12-22T15:03:00Z`, target `2026-12-22T16:25:00Z`, rec `2026-12-22T15:09:51.530908Z`, expires `2026-12-23T15:09:42.50719Z` | `st-johns` (`0`), `whitbourne` (`0`) | Offline read-only provider-format check (`socket.socket.connect` blocked); `sha256: fec77a8cf7e40f85fda537c9ec4d07d2449639e836428ba3f1e9ec123d57f261` |
| Negative fixture variants | `simulation` / empty `provider` | `2026-12-23T21:00:00Z` and midnight crossing `2026-12-24T02:50:00Z..04:00:00Z` | `st-johns`, `whitbourne` | Zero-lead Kp fallback, invalid timestamps, unverified mode, stale/expired, corrupt/out-of-range, ambiguous tie, magnetic coordinates, mixed evidence, private coords, horizon mismatch |

No live NOAA SWPC requests were executed and no raw payloads or private coordinates were committed.

## Results

### 1. Synthetic replay: 22:00 UTC target vs. 23:10 UTC setup (`simulation`, NOT provider data)

| Cutoff (UTC) | Selected edition | `supports_setup` | `forecast_support_status` | Setup − target offset | `next_update_utc` (`America/St_Johns`) | Late excluded | St. John's | Whitbourne |
|---|---|---|---|---:|---|---:|---|---|
| `2026-12-23T21:00:00Z` | `sim-ov-20261223-2200` (`22:00Z`) | `False` | `unsupported_beyond_forecast_target` | `-70.0 min` | `2026-12-23T21:05:00Z` (`2026-12-23T17:35:00-03:30`) | `1` | `0`, `native_zero`, `available=True` | `None`, `missing`, `available=False` |
| `2026-12-23T21:10:00Z` | `sim-ov-20261223-2315` (`23:15Z`) | `True` | `supported_future_target` | `+5.0 min` | `2026-12-23T21:15:00Z` (`2026-12-23T17:45:00-03:30`) | `0` | `35`, `positive`, `available=True` | `0`, `native_zero`, `available=True` |

Synthetic north cell `(53.0°, 307.0°)` at St. John's projects to:

- `110 km`: distance `605.25 km`, azimuth `358.16°` (`N`), altitude `7.485°`, `terrain_status: "unknown"` (or `"blocked"` against the synthetic `8–10°` north ridge fixture).
- `250 km`: distance `605.25 km`, azimuth `358.16°` (`N`), altitude `19.317°`, `terrain_status: "unknown"` (or `"eligible"` against the synthetic `8–10°` north ridge fixture).

### 2. Offline retained NOAA SWPC OVATION snapshot (`retained`, read-only)

Read offline (`socket.socket.connect` patched to raise) at `as_of_utc = 2026-12-23T13:00:00Z` with `cutoff_utc = 2026-12-22T15:10:00Z` and `arrival_plus_setup_utc = 2026-12-22T16:25:00Z`:

- `release_utc`: `None` (native SWPC JSON omits release time; never copied from `observation_utc`).
- `driver_mode`: `"unknown"`, `quality`: `None` → `supports_setup: False`, `forecast_support_status: "unverified_forecast_mode"`.
- Both sites carry `ovation_probability_pct: 0`, `value_status: "native_zero"`, `available: True`.

| Site | Native cell (lat, lon) | Surface distance (km) | Azimuth (°) | Compass | 110 km alt (°) | 250 km alt (°) | Matches `29-aurora-sightline` |
|---|---|---:|---:|---|---:|---:|---|
| `st-johns` | `(48, 307)` | `53.509` | `336.219` | `NW` | `63.624` | `77.448` | Yes (`336.219°`, `63.624°`, `77.448°`) |
| `whitbourne` | `(47, 306)` | `57.762` | `216.214` | `SW` | `61.833` | `76.484` | Yes (`216.214°`, `61.833°`, `76.484°`) |

### 3. Negative checks verified

- **Native zero vs. missing/corrupt/invalid/stale/expired:** `0` and `0.0` → `native_zero`/`available=True`; `None` → `missing`; `NaN`/`±inf`/`"0"`/`True`/`False` → `corrupt`; `-0.1`/`100.1`/`150` → `invalid`; `stale=True` or missing `expires_utc` → `stale`; `expired=True` or `expires_utc <= as_of_utc` → `expired` (all with `ovation_probability_pct=None`, `available=False`).
- **Constructor invariants:** Rejects conflated `(None, "native_zero", True)`, `(0, "native_zero", False)`, `(0, "missing", False)`, `(0, "stale", False)`, `(0, "expired", False)`, `(None, "missing", True)`, `(0, "positive", True)`.
- **Zero-lead Kp fallback:** `supports_setup: False`, `forecast_support_status: "zero_lead_fallback"`, `contemporaneous_at_setup: True` only when `setup == target`; positive lead with Kp mode returns `invalid_time_support`.
- **No silent fallback:** Empty `provider` query alongside registered `simulation` adapter returns `status: "coverage_missing"`, `events: []`, `silent_fallback_permitted: False`; expired/stale newer edition never falls back to older edition; missing cache path returns `None`.
- **Midnight crossing (`America/St_Johns`):** `2026-12-24T02:50:00Z` (`2026-12-23` local) to `2026-12-24T04:00:00Z` (`2026-12-24` local) flags `crosses_local_midnight: True` and formats `next_update_local` as `2026-12-24T00:00:00-03:30`.
- **Security & provenance:** Rejects magnetic coordinate frames, mixed `evidence_kind`, private coordinate keys in `metadata`, unregistered site IDs, ambiguous same-receipt ties, missing receipts, `release_utc > received_utc`, `observation_utc > received_utc`, and `release_utc > cutoff_utc`.

## Comparison vs. pinned M5 replay (`#739` / `aurora_geometry.py`) and M6.2.1 (`#827`)

| Aspect | Pinned M5 (`aurora_geometry.py` / `event_catalogue.py` / `#739`) | M6.2.1 (`event_index.py` / `#827`) | M6.2.6 (`aurora_adapter.py` / `#833`) |
|---|---|---|---|
| Plugin contract | Standalone `readiness()` + `event_record()` | Defines `EventAdapter` protocol & registry | Implements `EventAdapter` without editing `event_index.py` |
| Setup-time gate | `expired-before-setup` / `documented-at-setup` / `target-after-setup` | Window overlap only | Explicit `supports_setup`, `forecast_support_status` (`unsupported_beyond_forecast_target`, `supported_future_target`, `supported_at_setup`, `zero_lead_fallback`, `unverified_forecast_mode`), optional `tolerance_minutes` |
| Next update exposure | None | None | `next_update_utc` + `next_update_local` (`America/St_Johns`) from production cadence (`edition_cadence_estimate_not_sla`) |
| Native zero vs. missing | `Cell.native_intensity = 0` or `cell = None` | Track present/absent only | Explicit `value_status` (`native_zero` vs `missing`/`stale`/`expired`/`corrupt`/`invalid`) + `available` boolean + constructor invariants |
| Emission heights | `(110, 200, 230)` km default | Single `SkyPoint` track | `(110, 250)` km default (green + red) matching `#29`, customizable, plus site-matched `HorizonProfile` checks |
| Provider metric attribution | `native_intensity` on cell | Generic `attribution` | Explicit `noaa_swpc_ovation_probability_pct` + `probability_claim_status: "uncalibrated-withheld"` |

## Limitations and handoff to M6.5.3 (`#844`)

- **Unverified native SWPC metadata:** Real SWPC OVATION JSON omits `release_utc`, driver mode (`solar_wind` vs. `kp_fallback`), and quality flags; the retained snapshot therefore stays `unverified_forecast_mode` (`supports_setup: False`) rather than asserting confirmed forward lead.
- **Cadence vs. delivery SLA:** `next_update_utc` reflects nominal 5-minute production cadence, not a guaranteed delivery time or forecast horizon extension.
- **Point-instant model grid:** OVATION targets one instant, not a continuous observing window; cloud, twilight, lunar scattering, and measured local horizon uncertainty remain `unknown`, so visual, camera, and telescope outcomes remain `unknown`.
- **No optical calibration:** Zero matched storm observations exist here; OVATION percentages are never converted into trip-success probabilities.
- **Handoff for `#844` (M6.5.3):** Register `AuroraForecastAdapter` via `default_event_index(extra_adapters=(...))` or call `adapter.plan_aurora(...)` directly with `site_ids`, `arrival_plus_setup_utc`, and `decision_cutoff_utc`. Gate trip feasibility on `supports_setup` and `availability_status == "current"`, render `value_status == "native_zero"` distinctly from `"missing"`/`"stale"`/`"expired"`, display `next_update_utc` / `next_update_local` when `supports_setup` is `False`, and preserve `probability_claim_status == "uncalibrated-withheld"`.

## Reproduction commands

Run from the repository root (with the local Python venv):

```sh
PYTHONPATH=poc/map/server /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python -m unittest -v avalon.test_aurora_adapter avalon.test_aurora_geometry avalon.test_event_index
PYTHONPATH=poc/map/server /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python docs/experiments/29-aurora-sightline/retained.py
git diff --check 81ff2dff58d7a4ca3a9ab9ca683a53656a1c950f..HEAD
```

Observed results:

- `unittest`: `Ran 35 tests in 0.177s` — `OK` (includes offline read-only retained M4 cache test when `m4-cache.sqlite` is present).
- `docs/experiments/29-aurora-sightline/retained.py`: `PASS` on both retained two-site coordinates and 30/130-minute readiness fixture checks.
