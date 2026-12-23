# M6.5.2 · Construct matched directional weather scenarios

December 23, 2026 · [Issue #842](https://github.com/TusharSariya/advancedWeather/issues/842) · [Parent #821](https://github.com/TusharSariya/advancedWeather/issues/821) · [M5 replay #751](../../../m5/v4/replay/README.md) · [Final V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

This experiment adds [`poc/map/server/avalon/v4_live_scenarios.py`](../../../../../poc/map/server/avalon/v4_live_scenarios.py), a loopback-guarded `POST /avalon/v4/live-scenarios` route in [`poc/map/server/avalon/routes.py`](../../../../../poc/map/server/avalon/routes.py), and regression suite [`poc/map/server/avalon/test_v4_live_scenarios.py`](../../../../../poc/map/server/avalon/test_v4_live_scenarios.py). It joins native 64-member WeatherNext 3 cloud layers (`low_cloud_cover`, `medium_cloud_cover`, `high_cloud_cover`, `total_cloud_cover`) by `(utc_instant, site_id, member_id)` to per-site directional viewing paths (`#840`), carrying exact 8-mask overlap feasible envelopes (`v4_overlap.py`), paired regional path hypotheses with sub-hourly timing uncertainty (`v4_paths.py`), and un-renormalized missing/incompatible probability mass (`missing_mass`). All checks ran offline at **$0 spend** with zero provider requests, zero raw payload commits, and zero private coordinates.

## Inputs and scenario schema

| Component | Source contract | Role in `avalon-v4-live-scenarios/v1` |
|---|---|---|
| Live V4 request | [`v4_live_adapter.py`](../../../../../poc/map/server/avalon/v4_live_adapter.py) (`avalon-v4-live-request/v1`, #837) | Plan identity, `mode` (`live_plan` vs. explicit `pinned_replay`), `candidate_site_ids`, UTC `decision_cutoff`, `v4_settings`, ADR 0002 separation |
| Weather trajectories | [`wn3_refresh.py`](../../../../../poc/map/server/avalon/wn3_refresh.py) (`avalon-wn3-refresh/v1`, #834) | Native 64-member (`0..63` / `member-00..member-63`) cloud fractions in dimensionless unit `"1"` with separate release, readiness, receipt, valid, and expiry timestamps |
| Directional viewing path | [`site_viewing_direction.py`](../../../../../poc/map/server/avalon/site_viewing_direction.py) (`avalon-site-viewing-direction/v1`, #840) | Per-site `segments`, `unknown_intervals`, obstruction causes (`terrain_ridge`, `building_obstacle`, `below_horizon`, `below_min_clearance`), and independent `access_status` |
| Overlap & path engines | [`v4_overlap.py`](../../../../../poc/map/server/avalon/v4_overlap.py), [`v4_paths.py`](../../../../../poc/map/server/avalon/v4_paths.py), [`v4_worlds.py`](../../../../../poc/map/server/avalon/v4_worlds.py) | Exact 8-mask feasible vertex envelopes, shared cross-site regional path draws (`stationary`, `advected`, `advected-wide`, `strips`), and `JointWorlds` bridge for M6.5.3 (#844) |

Join keys are strictly UTC; local display mirrors use `America/St_Johns` (NST `UTC-03:30` in December, e.g. `2026-12-23T11:00:00Z` → `2026-12-23T07:30:00-03:30`). Nominal cell boxes for `v4_paths.py` are disjoint synthetic local-km footprints with zero latitude/longitude fields.

## Results and `#751` replay parity

| Verification | Result |
|---|---|
| Pinned `#751` deterministic CI fixture (St. John's + Whitbourne, leads 17–18, 64 members, 4 fields = 1,024 values) | `116/128` St. John's frames eligible, `106/128` Whitbourne frames eligible (`222` eligible, `34` incompatible), `36/64` (`9/16`) paired complete members, `28/64` (`7/16`) paired missing mass. `compare_with_m5_replay` reports `exact_parity: true`. |
| Local immutable `m5-wn3.sqlite` replay (when present; read-only `mode=ro&immutable=1`, metadata verified unchanged) | Independently reproduces exact `#751` counts: `116/128` St. John's, `106/128` Whitbourne, `222` eligible, `34` incompatible, `36/64` paired complete, `28/64` paired missing mass. No DB path or raw coordinates appear in serialized output. |
| Early cutoff before receipt (negative case on `m5-wn3.sqlite`) | `0` eligible frames, `paired_missing_mass = 1/1`, `status = "unavailable"`, zero silent fallback. |
| Dropped / corrupted hard-world anti-inflation proof | Baseline: 40 clear + 24 hard cloudy members (`score_bounds = [40/64, 40/64]`, `missing_mass = 0/1`). Dropping 1 hard cloudy frame yields `missing_mass = 1/64`, `lower = 40/64` (never inflated to `40/63`), `upper >= 40/64`. Dropping 10 hard cloudy frames yields `missing_mass = 10/64`, `lower = 40/64` (never inflated to `40/54`). Corrupting 10 hard cloudy frames into exact-union violations gives the same conservative non-inflating behavior. Dropping 1 clear frame strictly reduces `lower`. |
| Paired cross-site difference bounds | Computed member-by-member as `[lower(A - B), upper(A - B)]` with fixed denominator `64`. Dropping a hard world at site A never increases the lower bound on `A - B`. |
| Exact 8-mask overlap & `assume_cell_union=False` | Non-degenerate input `(0.4, 0.4, 0.4, 0.6)` preserves `vertex_count > 1`, `clear_fraction_exact = "2/5"`, and distinct probe sensitivity bounds (`calibrated: false`). Disabling `assume_cell_union` marks all 256 frames `unsupported`, sets `paired_missing_mass = 1/1`, and omits `path_hypotheses`. |
| Regional path hypotheses & sub-hourly timing | All four canonical presets (`stationary`, `advected` 1 km, `advected-wide` 12 km, `strips` 1 km, eastward `1/100 km/s`) preserve member identity across both sites with draw mass conserving `pass + fail + unknown = 1/1`. Out-of-bracket offset `-600s` before the first valid hour yields explicit `unknown` (`256/256`), never silently extrapolating. |
| Directional obstructions, terrain gaps & access (`#840`) | With 100% clear skies: `terrain_ridge`, `building_obstacle`, and `below_horizon` each force combined upper bound `0.0`. Incomplete terrain produces `has_terrain_gap: true`, `combined_bounds = [0, 1]`, and `missing_mass = 1/1`. Partial clear/obstructed hours use distribution-free Fréchet bounds (`max(0, w_lo + d_lo - 1)` to `min(w_hi, d_hi)`). `access_status = "closed"` stays `"closed"` even under clear sky and terrain. |
| `v4_worlds.join_worlds` bridge (handoff to `#844`) | Unresolved frames map to shared `Unknown` tokens over `[lower, upper]`; `joint.unknown_weight()` equals `28/64` on the `#751` fixture. |
| Negative cases & loopback API | Missing WN3 (`unavailable`), missing viewing direction (`partial`), late receipt (`receipt_after_cutoff`), late release (`release_after_cutoff`), expired snapshot (`expired`), incompatible units (`"%"` → `incompatible_unit`), simulation weather on a provider live plan (`simulation_disallowed_for_non_simulation_plan`), late viewing-direction cutoff (`viewing_cutoff_after_decision_cutoff`), `ensemble_mean_substituted: true`, private coordinate keys, uncalibrated probability claim keys, duplicate JSON keys (400), and cross-origin POST (403) all fail cleanly without fallback. |

## Comparison vs. pinned M5 replay (`#751`)

| Aspect | Pinned M5 replay (`#751` / `v4_replay.py`) | M6.5.2 live scenario constructor (`v4_live_scenarios.py`) |
|---|---|---|
| Input source | Hard-coded local `ExpandedIndex` two-town bundle (`st-johns`, `whitbourne`) | General `avalon-v4-live-request/v1` + `avalon-wn3-refresh/v1` + `avalon-site-viewing-direction/v1`, plus optional immutable `m5-wn3.sqlite` adapter |
| `#751` counts (leads 17–18, 64 members) | `116/128` STJ, `106/128` WTB, `222` eligible, `34` incompatible, `36/64` paired, `28/64` missing | Exact match (`exact_parity: true`, all deltas `0`) |
| Overlap representation | Midpoint triple-overlap law inside `v4_paths.py` | Carries exact 8-mask feasible vertex envelopes per frame (`v4_overlap.py`) alongside `v4_paths.py` draws and optional uncalibrated sensitivity probes |
| Directional viewing path | Not integrated with per-site `#840` terrain/building/lighting tracks | Conservative per-hour intersection with `terrain_ridge`, `building_obstacle`, `below_horizon`, `unknown_intervals`, and independent `access_status` |
| Anti-inflation guarantee | Preserves `28/64` paired missing mass on `#751` | Enforces fixed `64`-member denominator (`renormalization_applied: false`) and worst-case lower bounds for weather, directional gaps, and paired site differences |
| Output contract | `/avalon/trip-v4` replay response | `avalon-v4-live-scenarios/v1` via module and `POST /avalon/v4/live-scenarios`, plus `JointWorlds` bridge for M6.5.3 (#844) |

## Limitations and handoff to M6.5.3 (#844)

- **No calibrated probabilities or trip recommendations:** Every scenario emits `probability_claim_status: "uncalibrated-withheld"`. Default mask weights are clear-sky only `(1, 0, 0, 0, 0, 0, 0, 0)`; no cloud-layer transmittance is assumed.
- **No live provider collection or field verification:** Positive `#751` verification uses the existing retained local archive (`m5-wn3.sqlite`, run `2026-12-22T18:00:00Z`, leads 17–18, receipt `2026-12-23T03:36:28Z`, expiry `2026-12-30T03:22:10Z`). Real-world observing outcomes, GOES imagery/DQF, and live weather-to-seeing calibration remain open.
- **Nominal projected geometry:** Because private coordinates are excluded from live requests and scenarios, `v4_paths.py` runs on disjoint synthetic local-km footprints unless a caller supplies projected km bounds.
- **Path-law midpoint vs. vertex envelope:** `v4_paths.build_paths` samples the feasible triple-overlap midpoint law internally; exact 8-mask overlap extrema are carried separately in each frame's `overlap.mask_envelopes` and `overlap.score_bounds`.
- **Negative cutoff alignment:** `observing_plan/v1` rejects `decision_cutoff.cutoff_utc > interval.end_utc`, so replay negative cases at `2026-12-23T21:00:00Z` require an interval ending at or after `21:00Z` (or a cutoff strictly before the window's receipt timestamp when testing leads 17–18 `11:00Z–12:00Z`).
- **World-table enumeration:** `build_world_table_for_scenarios` returns `JointWorlds` without eagerly enumerating `.completions()`. Downstream M6.5.3 (#844) should aggregate `.unknown_weight()` or bound compatible assignments before enumerating completions across 64 members.

## Reproduce locally

Run from the repository root with the existing offline `uv` cache:

```sh
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest \
    poc/map/server/avalon/test_v4_cloud_inputs.py \
    poc/map/server/avalon/test_v4_overlap.py \
    poc/map/server/avalon/test_v4_paths.py \
    poc/map/server/avalon/test_v4_worlds.py \
    poc/map/server/avalon/test_v4_live_adapter.py \
    poc/map/server/avalon/test_v4_live_scenarios.py \
    -v

git diff --check 1438032510a269528a2b66ed602028787d89e912..HEAD
```

The test `test_reproduces_751_on_local_immutable_m5_sqlite_if_present` runs automatically when `~/.local/state/advancedWeather/m5-wn3.sqlite` is present and unexpired, and skips cleanly in CI environments without the private archive.
