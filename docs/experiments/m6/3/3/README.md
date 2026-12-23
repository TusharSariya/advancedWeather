# M6.3.3 · Refresh HRDPS layers through the available forecast

December 23, 2026 · [Issue #835](https://github.com/TusharSariya/advancedWeather/issues/835) · [Parent #819](https://github.com/TusharSariya/advancedWeather/issues/819) · [Upstream #828](../1/README.md) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `26c029db71c65e06d222a237627427ad6b0b73b1` (`origin/master`).
Cost: **$0 spend**, offline/local synthetic inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.3.3 adds an ECCC HRDPS cycle-manifest and layer refresh adapter (`avalon-hrdps-refresh/v1`) routed through `ProviderCachePolicy` (`#828`). It covers cloud (total, low, mid, high), precipitation (accumulated `APCP` with explicit accumulation interval bounds and derived non-negative step rates), wind (native `U`/`V` vector components preserved alongside derived speed/direction, plus automatic `WIND`/`WDIR` compatibility), temperature, and humidity (`RH` and dewpoint `DPT`) across published deterministic leads (`0..48`). It enforces ADR 0001 decision-cutoff exclusions, transparent partial-cycle rollovers, explicit out-of-coverage reporting beyond the final published lead, and zero silent fixture fallbacks.

## Inputs and dated references

| Input | Kind | Dates / Window (UTC) | Role in M6.3.3 |
|---|---|---|---|
| St. John's & Whitbourne anchors (`avalon-stjohns`, `avalon-whitbourne`) | Synthetic named footprints (no raw private coordinates) | `2026-12-23T21:00:00Z` (`2026-12-23T17:30:00-03:30` NST) | Negative ADR 0001 replay checks (newer `12Z` cycle received at `21:05Z` excluded at `21:00Z` cutoff; late per-lead receipt excluded until `21:10Z`), invalid/expired/revoked rejection |
| Eligible positive cycle fixtures (`06Z` full, `12Z` partial & full) | Synthetic test fixtures | `2026-12-23T06:00:00Z`–`2026-12-25T13:00:00Z` | Verifies final published lead boundary (`48` available, `49` out-of-coverage), cycle rollover (`12Z` leads `17–18` + `06Z` leads `25–26`), precipitation step/reset guards, wind vector coherence, and SQLite cache reuse |
| Distant event timing fixture | Synthetic timing fixture | `2027-01-10T01:30:00Z` | Verifies `hrdps_next_useful_check` returns `beyond_horizon` (`2027-01-08T01:30:00Z` / `2027-01-07T22:00:00-03:30` NST) with zero invented conditions |
| Retained M5 HRDPS pin metadata (`2026-12-22T00Z` & `2026-12-22T18Z`) | Local retained cache metadata (read-only inspection) | `18Z` run: `TCDC`, `WIND`, `WDIR`, `TMP`, `RH` (48 leads each); `00Z` run: `APCP`, `DPT`, `RH`, `TMP`, `WDIR`, `WIND` | Confirms real ECCC variable codes, levels, `ECCC Data Services End-use Licence 2.1.1` attribution, and absence of `LCDC`/`MCDC`/`HCDC` in the pinned M5 run (simulated in synthetic fixtures only) |
| Primary ECCC field audit | Historical audit ([Exp. 22](../../../22-hrdps-fields/README.md)) | Audited `2026-12-21` UTC | Source GRIB2 triplets, cycle cadence (`00/06/12/18 UTC`), `PT48H` max lead, rotated `2540 × 1290` grid, and release latency caveat (~3 h offset is not a verified SLA) |

No raw provider payloads, private coordinates, API keys, or real state DB paths are committed to version control. All unit tests run 100% offline from a clean checkout without network access or `eccodes` for the new adapter module.

## Artifacts

- Refresh adapter module: [`hrdps_refresh.py`](../../../../../poc/map/server/avalon/hrdps_refresh.py)
- Read-only loopback-guarded route in [`routes.py`](../../../../../poc/map/server/avalon/routes.py):
  - `GET /avalon/hrdps/layers` (same-origin, no query parameters, `Cache-Control: no-store`; exposes static layer schema, units, licence/pricing declarations only)
- Automated regression tests: [`test_hrdps_refresh.py`](../../../../../poc/map/server/avalon/test_hrdps_refresh.py)

## Cycle manifest and layer contract

### Provider attribution and admission policy

Every acquisition routes through [`ProviderCachePolicy.get_or_fetch`](../../../../../poc/map/server/avalon/provider_cache_policy.py) with:

- `provider_id = "eccc-hrdps"`, `product_id = "hrdps-continental-2.5km"`, `member_id = "deterministic"`
- `pricing_model = "free_public"`, `currency = "USD"`, `unit_rate_usd = 0`, `estimated_cost_usd = 0`
- `licence = "ECCC Data Server End-use Licence v2.1.1 (Open Government Licence - Canada)"`
- `attribution = "Data Source: Environment and Climate Change Canada (ECCC MSC Open Data)"`
- `silent_fallback_permitted = False`, `probability_claim_status = "uncalibrated-withheld"`

### Supported layers and native units

| Group | Layer ID | ECCC Code | Level | Native Units | Step Type | GRIB2 Triplet | Notes |
|---|---|---|---|---|---|---|---|
| `cloud` | `cloud_total` | `TCDC` | `Sfc` | `%` | `instant` | `0/6/1` | Validated `0..100` |
| `cloud` | `cloud_low` | `LCDC` | `Sfc` | `%` | `instant` | `0/6/3` | Explicitly unavailable when absent; never substituted with `TCDC` |
| `cloud` | `cloud_mid` | `MCDC` | `Sfc` | `%` | `instant` | `0/6/4` | Explicitly unavailable when absent |
| `cloud` | `cloud_high` | `HCDC` | `Sfc` | `%` | `instant` | `0/6/5` | Explicitly unavailable when absent |
| `precipitation` | `precipitation` | `APCP` | `Sfc` | `kg m**-2` | `accum` | `0/1/8` | Derived step `mm` and `mm/h` over explicit `[accum_start_utc, accum_end_utc]` |
| `wind` | `wind_u` / `wind_v` | `UGRD` / `VGRD` | `AGL-10m` | `m s**-1` | `instant` | `0/2/2`, `0/2/3` | Native `u`/`v` preserved; speed & direction derived |
| `wind` | `wind_speed` / `wind_dir` | `WIND` / `WDIR` | `AGL-10m` | `m s**-1` / `Degree true` | `instant` | `0/2/1`, `0/2/0` | Auto-selected for legacy M5-format manifests; `u`/`v` derived via `hr_surface.vector()` |
| `temperature` | `temperature` | `TMP` | `AGL-2m` | `K` | `instant` | `0/0/0` | Derived `derived_value_c` (`degC`) labelled separately |
| `humidity` | `humidity_rh` | `RH` | `AGL-2m` | `%` | `instant` | `0/1/1` | Validated `0..100` |
| `humidity` | `humidity_dewpoint` | `DPT` | `AGL-2m` | `K` | `instant` | `0/0/6` | Derived `derived_value_c` (`degC`) labelled separately |

### Key physical and temporal invariants

- **Cycle manifest parsing (`parse_cycle_manifest`):** Enforces `00/06/12/18 UTC` cycle boundaries, rejects `release_utc > received_utc`, `expires_utc <= received_utc`, leads outside `[0, 48]`, duplicate/bool leads, unknown layer IDs, and forbidden coordinate keys. Tracks actual published leads independently per cycle and per layer.
- **Window-scoped refresh (`intersecting_hourly_instants`):** Refreshes only UTC top-of-hour instants intersecting `[window_start_utc, window_end_utc]` (e.g., `[01:30Z, 02:00Z]` selects `01:00Z` and `02:00Z`, plus `lead - 1` when `APCP` step rate is requested). Repeated calls hit SQLite WAL cache with `0` network fetches.
- **Cycle rollover & ADR 0001 exclusion:** Eligible manifests are filtered against `decision_cutoff_utc` (excluding any cycle with `received_utc > cutoff` or `release_utc > cutoff`) and `now_utc` (`manifest_expired`). When a newer cycle is partially published (e.g., `12Z` leads `0..18`) and lacks a requested lead, the adapter never fabricates that lead; it records the skipped cycle reason (`lead_not_published_in_cycle`) and rolls over transparently to the older eligible cycle (`06Z`).
- **Precipitation non-negative guard (`compute_precip_step`):** Reuses [`hr_precip.difference`](../../../../../poc/map/server/avalon/hr_precip.py). Missing prior or current accumulation, `None`/`NaN`/`Inf`/negative values, baseline (`accum_start_utc`) mismatches, unsupported units, zero-duration intervals (`lead 0`), and decreasing/reset accumulations (`curr < prev`) all return `status="unavailable"` with explicit reasons (e.g., `non_monotonic_accumulation_reset`, `missing_prior_accumulation`) and **never** produce a negative rate or silent zero.
- **Wind vector coherence (`normalize_wind_sample`):** Preserves native `u`/`v` components (`component_source="native_uv"`) or `WIND`/`WDIR` (`component_source="native_speed_direction"`), marks missing direction as `partial`, and rejects cross-cycle vector mixing (`wind_component_cycle_mismatch`) if `U`/`V` or speed/direction originate from different cycles.
- **Out-of-coverage reporting (`hrdps_next_useful_check`):** Beyond the final published lead (`lead 49`), returns `status="unavailable"`, `reason="beyond_final_published_lead"`, never clamps to lead `48`, and reports the next 6-hourly covering cycle init plus an explicitly labelled estimated release time (`release_latency_status="estimated_from_cycle_cadence_not_sla"`).

## Comparison vs. pinned M5 HRDPS replay

| Aspect | Pinned M5 replay (`hr_full.py`, `hr_precip.py`, `hr_surface.py`, `m4/hrdps/`) | M6.3.3 `hrdps_refresh.py` (`#835`) |
|---|---|---|
| Cycle selection | Fixed hardcoded `RUN` constants (`2026-12-22T00Z` / `2026-12-22T18Z`) | Multi-cycle manifest selection across `00/06/12/18 UTC` with per-layer actual lead availability |
| Cycle rollover | Not supported | Rolls over unpublished leads from partial newer cycle to older eligible cycle with full audit trail |
| ADR 0001 cutoff | Enforced on retained SQLite reads in `m4/aurora` | Enforced on both manifest eligibility and per-lead `ProviderCachePolicy` pre-network/post-fetch gates |
| Cache policy integration | Legacy `m4.cache` (`CAMPAIGN_CACHE`) separate from Avalon M6 cache policy | Routed through `ProviderCachePolicy` (`#828`) with WAL persistence, single-flight dedup, and `$0` free-public ledger |
| Layer coverage | `TCDC`, `WIND`/`WDIR`, `TMP`, `RH` (plus separate `APCP` & `DPT` in `00Z`) | Unified contract for `cloud` (total/low/mid/high), `precipitation`, `wind` (`U`/`V` or `WIND`/`WDIR`), `temperature`, and `humidity` (`RH`/`DPT`) |
| Wind vector safety | `hr_surface.vector()` on same run only | Supports native `U`/`V` and `WIND`/`WDIR`, plus explicit cross-cycle component mismatch guard |
| Beyond final lead | Returns `None` or generic `why` string | Explicitly reports `beyond_final_published_lead` with `next_useful_check` in UTC and `America/St_Johns` |
| Precipitation guard | `hr_precip.difference()` returns `None` on reset/missing | Reuses `hr_precip.difference()`, validates `accum_start_utc` baseline matching, and marks slot `unavailable` (never negative or silent zero) |
| M5 backwards compatibility | Existing `hr_full`, `hr_precip`, `hr_surface`, and `m4.hrdps` modules | Unchanged; all existing test suites pass |

## Verification results

All checks ran locally with zero network access and zero spend:

| Command / Suite | Result |
|---|---|
| `poc.map.server.avalon.test_hrdps_refresh` (9 test methods) | **9 / 9 passed** |
| `poc.map.server.avalon.test_hr_full` | **5 / 5 passed** |
| `poc.map.server.avalon.test_hr_surface` | **2 / 2 passed** |
| `poc.map.server.avalon.test_provider_cache_policy` | **11 / 11 passed** |
| Combined `.venv` run (above 4 suites) | **27 / 27 passed** (0.525 s) |
| Combined offline `uv` run with `eccodes` (including `test_hr_precip` 4 / 4) | **31 / 31 passed** (0.629 s) |
| `poc.map.server.m4.hrdps.test_hrdps` (offline `uv` with `eccodes`) | **5 / 5 passed** (0.203 s) |

### Key acceptance check findings

- **Bugs caught and fixed during testing:**
  1. When `precipitation` lacked `lead - 1` in the manifest (`not manifest.has_lead(layer_id, lead - 1)`), the step dict was marked `unavailable` (`missing_prior_accumulation`) while the parent slot status remained `available`. Fixed so the parent slot is also marked `unavailable` (`freshness_status="unavailable"`, `reason="missing_prior_accumulation"`).
  2. When a target valid time was past lead `48` of the current cycle and `now_utc` matched the estimated release time of the covering next cycle, `hrdps_next_useful_check` now continues to return `next_expected_cycle_init_utc` and `next_expected_cycle_release_utc` with `release_latency_status="estimated_release_elapsed_not_sla"`.
  3. Added explicit cross-cycle guard preventing `U`/`V` or `WIND`/`WDIR` components from different cycles from being combined into a wind vector (`wind_component_cycle_mismatch`).
- **Final lead boundary:** Lead `48` (`2026-12-25T12:00:00Z`) returned `available` with `zone="NST"`, `offset="-03:30"`; lead `49` (`2026-12-25T13:00:00Z`) returned `unavailable` (`beyond_final_published_lead`) with `next_expected_cycle_init_utc="2026-12-23T18:00:00Z"` and `next_expected_cycle_release_utc="2026-12-23T21:00:00Z"` (`2026-12-23T17:30:00-03:30` NST).
- **Cycle rollover & cutoff:** At `decision_cutoff_utc="2026-12-23T21:00:00Z"`, partial `12Z` received at `21:05Z` was excluded (`receipt_after_cutoff`) and all 4 hours used `06Z`. At `21:10Z`, `12Z` supplied leads `17–18` (`rollover_used=False`) and `06Z` filled unpublished hours via leads `25–26` (`rollover_used=True`, `0` redundant fetches on cached `06Z` leads).
- **Precipitation invariant:** All 11 invalid/missing/reset/baseline-mismatch/unsupported-unit/reversed-interval cases returned `status="unavailable"`, `step_mm=None`, `rate_mm_per_hour=None`, and never a negative rate.
- **No silent fallback & privacy:** Expired manifests, malformed JSON, out-of-range percentages, `quality_flag="quarantined"`, footprint mismatches, wrong units, raw coordinate footprints (`"47.56,-52.71"`), and revoked providers were all rejected explicitly with zero fallback values.

## Limitations and evidence boundaries

- **Offline synthetic tests only for the refresh adapter:** No live HTTP fetch against `dd.weather.gc.ca` was performed under M6.3.3. A real transport callback plugged into `fetch_layer` must enforce streaming byte limits, HTTP timeouts, TLS verification, redirect limits, and GRIB2 decoding qualification (reusing `hr_surface.decode` / `hr_precip.decode`).
- **Low/mid/high cloud availability:** The retained M5 `2026-12-22T18Z` pin contains `TCDC` only (no `LCDC`/`MCDC`/`HCDC`). Tests for `cloud_low`, `cloud_mid`, and `cloud_high` use synthetic fixtures; live availability on the ECCC datamart must be verified when live transport is enabled.
- **Estimated publication delay is not an SLA:** `HRDPS_ESTIMATED_RELEASE_DELAY_HOURS = 3` is an explicitly labelled heuristic consistent with historical Last-Modified offsets (~2h55m–3h02m in [Exp. 22](../../../22-hrdps-fields/README.md)), not a guaranteed ECCC publication time.
- **No probability claims:** Output records carry `probability_claim_status = "uncalibrated-withheld"` per [ADR 0002](../../../../decisions/0002-provider-fidelity.md).

## Handoff notes for M6.3.4 (`#838`)

- Consume `parse_cycle_manifest`, `refresh_hrdps_for_window`, and `hrdps_next_useful_check` from [`poc/map/server/avalon/hrdps_refresh.py`](../../../../../poc/map/server/avalon/hrdps_refresh.py).
- Wire concrete ECCC GRIB2 decoding into the `fetch_layer` callback to emit `avalon-hrdps-layer-record/v1` payloads backed by the existing `hr_surface` / `hr_precip` qualifiers; keep raw GRIB2 files outside Git.
- Display `rollover_events`, `excluded_cycles`, and `out_of_coverage_slots` explicitly in downstream UI/decision surfaces so observers see when older cycles supply later hours and when a target lies beyond lead `48`.

## Reproduction commands

Run from the repository root (or `/Users/tusharsariya/Projects/advancedWeather-835-m6`):

```sh
# 1. HRDPS refresh + related Avalon suites (no network, no eccodes required)
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest \
  poc.map.server.avalon.test_hrdps_refresh \
  poc.map.server.avalon.test_hr_full \
  poc.map.server.avalon.test_hr_surface \
  poc.map.server.avalon.test_provider_cache_policy -v

# 2. Full offline suite including eccodes-backed hr_precip tests
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy --with eccodes \
  python -B -m unittest \
  poc.map.server.avalon.test_hr_precip \
  poc.map.server.avalon.test_hrdps_refresh \
  poc.map.server.avalon.test_hr_full \
  poc.map.server.avalon.test_hr_surface \
  poc.map.server.avalon.test_provider_cache_policy -v

# 3. Existing M4 HRDPS unit tests (offline with eccodes)
PYTHONPATH=poc/map/server:. uv run --offline --with eccodes \
  python -B -m unittest poc.map.server.m4.hrdps.test_hrdps -v
```
