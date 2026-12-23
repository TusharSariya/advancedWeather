# M6.4.3 · Check the viewing direction at each site

December 23, 2026 · [Issue #840](https://github.com/TusharSariya/advancedWeather/issues/840) · [Parent #820](https://github.com/TusharSariya/advancedWeather/issues/820) · [Upstream M6.2.1 (#827)](https://github.com/TusharSariya/advancedWeather/issues/827) · [Upstream M6.4.1 (#836)](https://github.com/TusharSariya/advancedWeather/issues/836) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `cb4fa2c2d649ef0d1ea68060596da07780c39cbd` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.4.3 adds [`site_viewing_direction.py`](../../../../../poc/map/server/avalon/site_viewing_direction.py), regression tests in [`test_site_viewing_direction.py`](../../../../../poc/map/server/avalon/test_site_viewing_direction.py), and a loopback-guarded endpoint `POST /avalon/sites/viewing-direction` in [`routes.py`](../../../../../poc/map/server/avalon/routes.py) (`avalon-site-viewing-direction/v1`). For each candidate site and target sky track `(utc, azimuth_deg, altitude_deg)`, it joins:

1. **Terrain horizon profile** (HRDEM/MRDEM/synthetic vertical datum, declared `sector_width_deg`, `resolution_m`, uncertainty `margin_deg`, explicit coverage mask).
2. **Building/obstacle footprints** (azimuth span, angular elevation, `margin_deg`, vertical datum, explicit survey coverage mask).
3. **Directional sky brightness / VIIRS glare sectors** (radiance, uncalibrated glare band, local glare, scattered skyglow, lunar/snow flags, cloud masking, retrieval age, coverage mask).

It computes combined effective obstruction elevation (`max(terrain_elev, building_elev)` where covered), preserves declared angular resolution and per-layer coverage masks, and splits the event interval into exact UTC and `America/St_Johns` segments classified as `clear`, `obstructed`, or `unknown`.

## Inputs and join schema

### Replay windows and test dates

- **Negative / default replay (`America/St_Johns` display, UTC join):** Cutoff `2026-12-23T21:00:00Z` (`2026-12-23T17:30:00-03:30` NST) for St. John's (`st-johns`) and Whitbourne (`whitbourne`), covering ridge sweeps, altitude crossings, missing/masked/stale/expired/late terrain, building obstruction, datum mismatch, snow/cloud-masked lighting, `below_horizon`, `missing_track`, and darkness-vs-access separation.
- **Positive upcoming event-date fixture (simulated only):** `2027-01-10T03:20:00Z` to `2027-01-10T03:40:00Z` (`2027-01-09 23:50` to `2027-01-10 00:10` NST, crossing local midnight) with cutoff `2027-01-10T01:00:00Z` and north-wrapping `358°..2°` ridge and `355°..5°` lighting sectors.
- **DST test vectors:** Ambiguous fall-back wall time `2026-11-01T01:30:00` and nonexistent spring-forward wall time `2026-03-08T02:30:00` are rejected without explicit UTC offsets.

All fixtures are synthetic/simulated (`evidence_kind: "simulation"`, `has_simulation: true`) or negative validation inputs. No raw provider payloads, API keys, private coordinates, or personal routes are committed.

### Combined layer schema (`avalon-site-viewing-direction/v1`)

| Field / Layer | Contract & Key Fields | Invariant / Failure Handling |
|---|---|---|
| `terrain` | `site_id`, `source`, `edition`, `product`, `resolution_m`, `sector_width_deg`, `vertical_datum` (default required `CGVD2013`), `release_utc`, `received_utc`, `expires_utc`, `sectors[]` (`azimuth_min_deg`, `azimuth_max_deg`, `elevation_deg`, `margin_deg`, `covered`, `masked`, `gaps`) | Missing, masked, null-elevation, stale (missing receipt/expiry), expired (`<= as_of_utc`), late (`> decision_cutoff_utc`), site-mismatched, or datum-mismatched terrain forces `status: "unknown"` — never `clear` |
| `buildings` | `site_id`, `source`, `edition`, `vertical_datum`, `covered`, `coverage_sectors[]`, `obstacles[]` (`obstacle_id`, `kind`, `azimuth_min_deg`, `azimuth_max_deg`, `elevation_deg`, `margin_deg`, `height_m`, `distance_m`, `vertical_datum`) | Combined effective obstruction is `max(terrain_elev, building_elev)` where both covered; datum mismatch, stale, expired, late, or site-mismatched building layers yield `unknown` |
| `lighting` | `site_id`, `source`, `edition`, `product`, `units` (`nW cm^-2 sr^-1`), `date`, `sectors[]` (`azimuth_min_deg`, `azimuth_max_deg`, `radiance`, `glare_class`, `local_glare`, `scattered_skyglow`, `lunar_flag`, `snow_flag`, `cloud_masked`, `retrieval_age_days`, `covered`, `masked`) | `snow`, `cloud_masked`, `masked`, stale, expired, or late sectors withhold radiance and set `glare_class: "unknown"`; `scattered_skyglow` stays `"unknown"` unless measured; darkness never alters `access_status` |
| `track[]` | `utc` (or `valid_utc` for [`event_index.py`](../../../../../poc/map/server/avalon/event_index.py) `SkyPoint` interop), `azimuth_deg`, `altitude_deg` | Cropped to optional `event_interval`; uncovered leading/trailing spans or empty tracks emit explicit `unknown` (`missing_track`) segments; conflicting positions at identical timestamps raise `conflicting_track_timestamp` |
| `access_status` / `access_disposition` | Preserved verbatim from [`site_shortlist.py`](../../../../../poc/map/server/avalon/site_shortlist.py) (`verified_open`/`closed`/`unknown`; `eligible`/`excluded`/`unresolved`) with `access_reasons` | Strictly independent of sky darkness and viewing clearance; every site carries `darkness_cannot_prove_access: true` |
| `segments[]` | `start_utc`, `end_utc`, `duration_seconds`, `start_local`/`end_local` (`America/St_Johns`), `crosses_local_midnight`, `start_azimuth_deg`/`end_azimuth_deg`, `compass_start`/`compass_end`, `status` (`clear`/`obstructed`/`unknown`), `cause` (`terrain_ridge`/`building_obstacle`/`below_horizon`/`below_min_clearance`), `gaps[]`, `coverage`, `effective_obstruction_deg`, `effective_upper_deg`, `lighting`, `support` | Split at exact shortest-arc sector boundaries (including `355°..5°` north wrap-around) and exact linear altitude crossings; adjacent identical segments merge deterministically |
| `sector_profile[]` | Per-azimuth-sector combined `effective_obstruction_deg`, `effective_upper_deg`, `sector_width_deg`, `terrain_covered`, `buildings_covered`, `lighting_covered`, `controlling_source`, `lighting`, `gaps` | Preserves native angular resolution and explicit coverage masks across all layers |

### API endpoint

- `POST /avalon/sites/viewing-direction` in [`routes.py`](../../../../../poc/map/server/avalon/routes.py): loopback-guarded (`private_replay`), same-origin, rejects query strings (`400`), non-JSON `Content-Type` (`400`), `Content-Encoding` (`400`), duplicate JSON keys (`400`), payloads over 256 KiB (`413`), private coordinate keys (`400`), and invalid timestamps/DST (`400`). Emits `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, and CSP headers.

## Comparison vs. pinned M5 directional replay

Baseline references: [`synthetic-replay.json`](../../../directional-visibility/synthetic-replay.json), [`direction_panel.mjs`](../../../../../poc/map/server/avalon/direction_panel.mjs), [`geometry.py`](../../../../../poc/map/server/avalon/geometry.py), [`terrain_samples.mjs`](../../../../../poc/map/server/avalon/terrain_samples.mjs), [`lighting_samples.mjs`](../../../../../poc/map/server/avalon/lighting_samples.mjs), [`21-horizon-mask`](../../../21-horizon-mask/README.md), and [`26-directional-light`](../../../26-directional-light/README.md).

| Aspect | Pinned M5 directional replay | M6.4.3 Site Viewing Direction (`#840`) |
|---|---|---|
| Scope | Single fixed site (`whitbourne`) and single target (`jupiter`) at two discrete sample timestamps (`00:00Z`, `01:30Z`) | Multi-site evaluation combining candidate sites from [`site_shortlist.py`](../../../../../poc/map/server/avalon/site_shortlist.py) with arbitrary target tracks over an event interval |
| Obstruction sources | Flat scalar `horizon_bounds_deg: [0, 1]` with no sector resolution, buildings, or directional lighting join | Joins terrain horizon sectors (datum + `sector_width_deg` + `margin_deg`), building/obstacle footprints, and VIIRS/glare sectors with `max(terrain, building)` effective elevation |
| Interval splitting | Point-in-time status only (`clear` / `blocked` / `uncertain` / `unknown`) | Exact sub-interval splitting at sector boundaries (including north wrap-around) and altitude crossings into UTC & `America/St_Johns` `clear`, `obstructed`, and `unknown` segments |
| Missing terrain & datum checks | `horizon_trace` marks missing sector `unknown`; no layer expiry or building datum check | Missing/masked/stale/expired/late/site-mismatched/datum-mismatched terrain or datum-mismatched/stale/late buildings all return `unknown` with explicit gap codes |
| Lighting & glare | Not joined in Python replay (`lighting_samples.mjs` stood alone) | Joined per sector with snow/cloud masking, retrieval age, local glare, and `scattered_skyglow: "unknown"` (never zeroed by terrain shielding) |
| Access separation | Not carried in directional replay | Carries `access_status`, `access_disposition`, and `access_reasons` verbatim; `darkness_cannot_prove_access: true` |
| Backwards compatibility | M5 endpoints and JS modules unchanged | Additive Python module and `POST /avalon/sites/viewing-direction` route only; existing suites stay green |

## Verification results

All checks ran locally with zero network access and $0 spend:

| Command / Suite | Result |
|---|---|
| `test_site_viewing_direction` (11 tests) + `test_event_index` (11) + `test_site_shortlist` (12) + `test_ray_geometry` (7) | **41 / 41 passed** (0.165 s) |
| `test_directional_profile` (5 tests) | **4 passed, 1 skipped** (`Optional retained campaign check`, 0.073 s) |
| `test_terrain_samples.mjs` + `test_lighting_samples.mjs` (12 tests) | **10 passed, 2 skipped** (local `#470` / retained Whitbourne crops absent in clean worktree) |
| `test_direction_panel.mjs` (Playwright browser test) | **Not run in clean worktree** (`poc/map/web/node_modules/playwright-core` not installed; `direction_panel.mjs` unchanged) |

### Critical acceptance test outcomes verified

- **Ridge removes only obstructed intervals:** Track sweeping `80° -> 100°` over 60 minutes at `12°` altitude across an `88°..94°` ridge (`18° ± 0.5°`) splits into **3 exact segments**: `clear` (`22:00Z..22:24Z`, `18:30..18:54` NST), `obstructed` (`terrain_ridge`, `22:24Z..22:42Z`), and `clear` (`22:42Z..23:00Z`), totaling `2520 s` clear and `1080 s` obstructed with `sector_width_deg: 2.0` preserved. An altitude-rising track (`6.5° -> 14.5°`) against a `10° ± 0.5°` ridge splits cleanly at `22:20Z` (`obstructed` -> `clear`).
- **Missing terrain cannot certify clearance:** Target at `75°..78°` altitude with missing sector, masked sector (`masked: true`, `elevation_deg: null`), absent terrain layer, or mismatched `site_id` (`st-johns` terrain on `whitbourne`) returns `overall_status: "unknown"`, `clear_intervals: []`, and `terrain_covered: false`.
- **Darkness never proves access:** Feeding `site_shortlist.py` output (`st-johns` `unknown`/`unresolved`, `closed-dark-park` `closed`/`excluded`) with `radiance: 0.0`, `glare_class: "dark"`, and clear `0°` terrain yields `overall_status: "clear"` and `glare_class: "dark"` while leaving `access_status` and `access_disposition` completely unchanged (`darkness_cannot_prove_access: true`).
- **Building obstruction & north wrap-around:** Building obstacle spanning `120°..130°` at `16° ± 0.5°` splits a `10°` track into `clear -> obstructed (building_obstacle) -> clear` with `effective_obstruction_deg: 16.0`. North-wrapping ridge `358°..2°` splits a `355° -> 5°` track crossing local midnight (`2027-01-09` -> `2027-01-10` NST) cleanly at `03:26Z..03:34Z`.
- **ADR 0001 / ADR 0002 & privacy negatives:** Terrain datum mismatch (`CGVD28`), building datum mismatch (`ellipsoidal`), missing `expires_utc` (`stale_terrain`), expired terrain (`expired_terrain`), late terrain received 1 second after cutoff (`excluded_late: true`, `late_terrain_after_cutoff`), snow/cloud-masked lighting (`glare_class: "unknown"`), `below_horizon`, `missing_track`, ambiguous/nonexistent DST wall times, forbidden coordinate keys, raw coordinate pairs in labels, and route guards (`403` cross-origin, `400` query/content-type/duplicate-key/coord-leak, `413` oversized body) all pass.

## Limitations and ADR references

- **Synthetic fixtures only (no live provider ingestion):** Real HRDEM/MRDEM continuous bearing profiles, surveyed building footprints, and qualified NASA Black Marble V2 / EOG VIIRS rasters are not fetched or bundled here.
- **No physical scattering, refraction, or canopy-transparency model:** Terrain ridges do not zero `scattered_skyglow`; radiance bands are uncalibrated relative classes and are not converted to Bortle class, limiting magnitude, or trip-success probabilities (`probability_claim_status: "uncalibrated-withheld"`).
- **Point-track linear interpolation:** Between consecutive track samples, azimuth uses shortest-arc linear interpolation and altitude uses linear interpolation; curved apparent tracks or extended solar/lunar disks require upstream dense sampling.
- **Browser test note:** `test_direction_panel.mjs` requires `playwright-core` under `poc/map/web/node_modules`, which is absent in this isolated worktree. No browser UI files were changed.
- **References:** [PRD 0001](../../../../prd/0001-observing-trip.md), [RFC 0001](../../../../rfc/0001-replay.md), [ADR 0001](../../../../decisions/0001-forecast-availability.md), [ADR 0002](../../../../decisions/0002-provider-fidelity.md).

## Handoff notes for M6.4.4 (#841) and M6.5.2 (#842)

- **M6.4.4 (#841):** Consume `clear_intervals`, `obstructed_intervals` (with `cause`), `unknown_intervals` (with `gaps`), `coverage_summary`, and `sector_profile` from `evaluate_sites_viewing_direction` (or `POST /avalon/sites/viewing-direction`). Keep `access_status` / `access_disposition` visually and logically separate from sky clearance and darkness badges; never render `unknown` terrain as clear or `dark` sectors as open/permitted.
- **M6.5.2 (#842):** Gate site feasibility on both `access_disposition == "eligible"` (from `#836`) and usable `clear_intervals` intersected with weather/cloud/exposure windows. Treat `unknown_intervals` (`missing_terrain_coverage`, `stale_terrain`, `datum_mismatch`, `late_terrain_after_cutoff`) as unresolved evidence gaps rather than failures or clear passes, and preserve `has_simulation` and `probability_claim_status: "uncalibrated-withheld"`.

## Reproduction commands

Run from the repository root:

```sh
# 1. M6.4.3 viewing direction + upstream event index, site shortlist, ray geometry, and directional profile tests
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest \
  poc.map.server.avalon.test_site_viewing_direction \
  poc.map.server.avalon.test_event_index \
  poc.map.server.avalon.test_site_shortlist \
  poc.map.server.avalon.test_ray_geometry \
  poc.map.server.avalon.test_directional_profile -v

# 2. Existing Node terrain and lighting sample unit tests (no browser required)
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_terrain_samples.mjs \
  poc/map/server/avalon/test_lighting_samples.mjs
```
