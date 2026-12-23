# M6.2.5 · Discover comets, occultations and illuminated passes

December 23, 2026 · [Issue #832](https://github.com/TusharSariya/advancedWeather/issues/832) · [Parent #818](https://github.com/TusharSariya/advancedWeather/issues/818) · [Upstream M6.2.1 (#827)](https://github.com/TusharSariya/advancedWeather/issues/827) · [Downstream M6.5.3 (#844)](https://github.com/TusharSariya/advancedWeather/issues/844) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `e34796d97f9d2e4c815022084cfa50d18393ba05` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.2.5 implements an `EventAdapter` plugin (`avalon-transient-events-adapter/v1`, categories `("comet", "occultation", "satellite_pass")`) for [`event_index.py`](../../../../../poc/map/server/avalon/event_index.py) without modifying `event_index.py` (registering via `register_transient_events_adapter()` or `default_event_index(extra_adapters=...)`). It normalizes dated orbital and track records from the MPC/Horizons, Occult/IOTA/Gaia, and CelesTrak/TLE/OMM contracts while bridging directly from merged M5 [`brief_events.py`](../../../../../poc/map/server/avalon/brief_events.py) (`#712`) and [`object_geometry.py`](../../../../../poc/map/server/avalon/object_geometry.py) (`#711`).

Every output enforces ADR 0001 (UTC joins, `America/St_Johns` display, explicit release/receipt/valid/expiry/orbital-epoch timestamps, strict decision-cutoff exclusion before winner selection) and ADR 0002 (explicit `evidence_kind`, strict site isolation, zero silent fixture fallback, no uncalibrated probability claims).

## Artifacts

- Adapter plugin, bridges & offline normalizers: [`transient_events_adapter.py`](../../../../../poc/map/server/avalon/transient_events_adapter.py)
- Regression test suite: [`test_transient_events_adapter.py`](../../../../../poc/map/server/avalon/test_transient_events_adapter.py)
- Experiment report: `docs/experiments/m6/2/5/README.md` (this file)
- Core index & M5 modules kept untouched: [`event_index.py`](../../../../../poc/map/server/avalon/event_index.py), [`brief_events.py`](../../../../../poc/map/server/avalon/brief_events.py), [`object_geometry.py`](../../../../../poc/map/server/avalon/object_geometry.py), [`event_catalogue.py`](../../../../../poc/map/server/avalon/event_catalogue.py)

## Normalization schema

| Contract component | Preserved fields | Key invariants |
|---|---|---|
| `TransientProvenance` | `provider_id`, `provider_edition`, `revision`, `evidence_kind`, `orbital_epoch_utc`, `max_orbital_age_seconds`, `release_utc`, `received_utc`, `expires_utc`, `native_time_scale`, `native_epoch_text`, `frame`, `content_sha256` | Default orbital age caps: `86400 s` (`satellite_pass`), `14 d` (`occultation`), `30 d` (`comet`). Missing `expires_utc` or missing `orbital_epoch_utc` marks `stale` and suppresses predictions. |
| `FootprintCoverage` | `kind` (`point_list`, `shadow_corridor`, `pass_swath`, `unknown`), `covered_site_ids`, `centerline_km`, `corridor_half_width_km`, `one_sigma_half_width_km`, `three_sigma_half_width_km` | Explicit site list only; empty never implies global validity. Any track key missing from `covered_site_ids` fails closed (`footprint_site_mismatch`). |
| `UncertaintySpec` | `basis`, `timing_sigma_seconds`, `cross_track_sigma_km`, `along_track_sigma_km`, `angular_sigma_arcsec`, `shared_path_error`, `error_structure_id` | Shared path error correlation across sites preserved for occultations and satellite passes per V4 `#682`. |
| `CometRecord` (`comet`) | `designation`, `observation_arc_days`, `orbital_elements`, `motion_deg_per_hour`, `motion_pa_deg`, `solar_elongation_deg`, `coma_diameter_arcmin`, `tail_length_deg`, `tail_pa_deg`, `total_magnitude`, per-site `site_tracks` | Rejects private coordinate keys recursively and raw coordinate pairs in text fields. |
| `OccultationRecord` (`occultation`) | `target_body`, `target_star`, `magnitude_drop`, `star_magnitude`, `max_duration_seconds`, `precision_seconds`, `observation_reports_excluded`, per-site `OccultationSiteTrack` with `D`/`R`/`MID` `OccultationContact` | Exact trailing fractional digits retained (`utc`, `local_iso_verbatim`, `precision_seconds`). Outside-path sites cannot carry `D`/`R` contacts. Observation reports cannot be used as prediction inputs. |
| `SatellitePassRecord` (`satellite_pass`) | `object_name`, `norad_cat_id` (6+ digits preserved), `object_id`, `element_representation`, `element_set_no` (not a revision rank), `pass_cadence_seconds`, per-site `SatellitePassSiteTrack` with `rise_utc`, `culmination_utc`, `set_utc`, `shadow_entry_utc`, `shadow_exit_utc`, `illumination_intervals` | Legacy `TLE` fails closed for `NORAD_CAT_ID > 99999` (`legacy_tle_id_overflow`). Linear zero-crossing interpolation preserves subsecond shadow entry/exit; `dark_pass` stays distinct from `unknown`. |

## Inputs and evidence classification

No live MPC, Horizons, OccultWatcher/IOTA, Gaia, or CelesTrak payloads were requested during this offline run. Prior source audits: [`source-mpc/README.md`](../../../source-mpc/README.md), [`source-occult/README.md`](../../../source-occult/README.md), and [`source-celestrak/README.md`](../../../source-celestrak/README.md).

| Input | Evidence kind | Sites | Purpose |
|---|---|---|---|
| `build_synthetic_transient_adapter()` — `synthetic-comet-c2026-a1` | `simulation` | `st-johns`, `whitbourne` | Synthetic comet with orbital epoch, motion/PA, solar elongation, coma/tail metadata, and per-site tracks |
| `build_synthetic_transient_adapter()` — `synthetic-occult-star-2026-12-24` | `simulation` | `st-johns` only | Millisecond `D`/`R` occultation missing `whitbourne` to verify strict site isolation |
| `build_synthetic_transient_adapter()` — `synthetic-pass-100123-2026-12-24` | `simulation` | `st-johns` only | Six-digit `NORAD_CAT_ID=100123` illuminated pass crossing local midnight and clipped at Earth shadow entry; missing `whitbourne` |
| [`source-mpc/fixture.json`](../../../source-mpc/fixture.json), [`source-occult/fixture.json`](../../../source-occult/fixture.json), [`source-celestrak/fixture.json`](../../../source-celestrak/fixture.json) | `simulation` | fixture-defined (`st-johns` only for OccultWatcher Station 1) | Offline contract-normalizer regression tests |
| Replay cutoff `2026-12-23T21:00:00Z` negative cases | `simulation` / empty `provider` | `st-johns`, `whitbourne` | Expired orbital epochs, window exceeding epoch limit, missing expiry/epoch, late-edition exclusion, and `coverage_missing` without silent fallback |

## Observed test results (synthetic fixtures — NOT provider measurements)

### 1. Site isolation (critical acceptance check)

| Event | Query sites | `st-johns` output | `whitbourne` output |
|---|---|---|---|
| `synthetic-occult-star-2026-12-24` | `st-johns`, `whitbourne` | `status: "resolved"`, `D: 2026-12-24T01:14:22.370Z` (`2026-12-23T21:44:22.370-03:30` NST), `R: 2026-12-24T01:14:30.610Z`, `duration_seconds: 8.24`, `precision_seconds: 0.001` | `status: "unknown"`, `in_footprint: null`, `contacts: {}`, `missing_reasons: ["missing_site_track", "outside_declared_footprint"]`, `visibility_status: "unknown"` |
| `synthetic-pass-100123-2026-12-24` | `st-johns`, `whitbourne` | `status: "resolved"`, `rise_utc: 2026-12-24T03:28:07.273Z` (`2026-12-23T23:58:07.273-03:30` NST), `culmination_utc: 2026-12-24T03:29:40.000Z`, `shadow_entry_utc: 2026-12-24T03:29:30.000Z`, `set_utc: 2026-12-24T03:30:57.143Z` (`2026-12-24T00:00:57.143-03:30` NST), `crosses_local_midnight: True`, 1 illuminated interval (`82.727 s`, `clipped_start_by: "rise"`, `clipped_end_by: "shadow_entry"`) | `status: "unknown"`, `in_footprint: null`, `illumination_intervals: []`, `shadow_entry_utc: null`, `shadow_exit_utc: null`, `illumination_status: "unknown"`, `missing_reasons: ["missing_site_track", "outside_declared_footprint"]` |
| `synthetic-occult-star-2026-12-24` | `whitbourne` only | not requested | `status: "empty_search"`, `events: []` (zero inherited events or contacts) |

An additional test declares `whitbourne` inside `footprint.covered_site_ids` without providing a `whitbourne` track and confirms `resolve_site()` still returns `status: "unknown"`, `missing_reasons: ["missing_site_track"]`, and `contacts: {}`.

### 2. Expired orbital inputs suppress predictions (critical acceptance check)

- **Expired OMM satellite pass (`orbital_epoch_utc: 2026-12-22T12:00:00Z`, 33 h old at `2026-12-23T21:00:00Z`, even with unexpired snapshot `expires_utc: 2026-12-28T00:00:00Z`):** `EventIndex.query()` returns `status: "expired"`, `events: []`, `unavailable_events` carries `orbital_status: "expired"`, `suppressed_reason: "orbital_elements_expired"`, `predictions_suppressed: True`, `predicted_count: 0`, `illumination_intervals: []`, `rise_utc: null`, and `visibility_status: "unknown"`.
- **Window extending past element age limit (`as_of` only 9 h post-epoch, `valid_end` 30 h post-epoch > 24 h):** suppressed with `suppressed_reason: "orbital_elements_expired"` and `event_window_exceeds_element_age_limit`.
- **Expired occultation astrometry (`> 14 d` old) and expired comet (`expires_utc <= as_of_utc`):** both return `status: "expired"`, `events: []`, `predictions_suppressed: True`, `predicted_count: 0`, empty `contacts` / `sky_tracks`.
- **Missing `expires_utc` or missing `orbital_epoch_utc`:** both return `status: "stale"`, `predictions_suppressed: True`, with `missing_expires` or `missing_orbital_epoch`.

### 3. Subsecond precision, cutoff enforcement & no silent fallback

- Non-round linear shadow crossing test (`+1.23°` to `-0.77°` over `1.000 s`) resolves `shadow_entry_utc: 2026-12-24T03:29:01.615Z` (`2026-12-23T23:59:01.615-03:30` NST) and `shadow_exit_utc: 2026-12-24T03:29:03.250Z`.
- Late orbital edition (`r2-late`, received `2026-12-23T21:10:00Z`) is excluded before winner selection at `2026-12-23T21:00:00Z`; `r1` remains selected and `excluded_editions` records `receipt_after_cutoff`.
- Querying `evidence_kinds=("provider",)` against an empty provider adapter registered alongside the synthetic simulation adapter returns `status: "coverage_missing"`, `events: []`, `silent_fallback_permitted: False`, `probability_claim_status: "none"`.
- Mixing record `evidence_kind` against adapter `evidence_kind`, legacy `TLE` with 6-digit `NORAD_CAT_ID`, private coordinate keys, raw coordinate pairs in titles, naive RFC 3339 timestamps, outside-path `D`/`R` contacts, and `observation_reports_excluded=False` all fail closed with structured `EventIndexError` codes.

## Comparison vs. pinned M5 replay (`brief_events.py` / `#712`)

The pinned M5 trace [`docs/experiments/avalon/event-geometry/brief-events/trace.json`](../../../avalon/event-geometry/brief-events/trace.json) matches `test_brief_events --trace` **byte-for-byte** (unchanged).

| Aspect | Pinned M5 (`brief_events.py` / `#712`, `object_geometry.py` / `#711`) | M6.2.5 (`transient_events_adapter.py` / `#832`) |
|---|---|---|
| Event index integration | Standalone calls outside `EventIndex` | Plug-in `EventAdapter` for `event_index.py` (`comet`, `occultation`, `satellite_pass`) without modifying `event_index.py` |
| Subsecond formatting | `stamp()` strips trailing fractional digits (e.g., `.500000Z` / whole seconds) | Verbatim fractional-second preservation (`utc`, `local_iso_verbatim`, `precision_seconds`) |
| Missing site behavior | `occultation()` requires both sites in prediction and returns event-level mismatch when one is absent | Per-site isolation emits resolved contacts for covered site (`st-johns`) and explicit `unknown` (`missing_site_track`) for missing site (`whitbourne`) without inheriting |
| Orbital expiry handling | `illuminated_pass()` checks element age; `occultation()` and `Comet` rely on snapshot `expires_utc` only | Unified `_evaluate_orbital_status()` checks snapshot expiry AND per-class orbital epoch age at both `as_of_utc` and `valid_end_utc`, clamping `EventEdition.expires_utc` so `EventIndex.query()` emits `status: "expired"` and `events: []` |
| Shadow entry/exit | Returns `illuminated_intervals` only | Adds explicit subsecond `shadow_entry_utc` / `shadow_exit_utc`, `clipped_start_by` / `clipped_end_by`, and `America/St_Johns` midnight-crossing flag |
| Uncertainty & long IDs | Timing uncertainty scalar only; caller manages IDs | Structured `UncertaintySpec` (`cross_track_sigma_km`, `timing_sigma_seconds`, `shared_path_error`, `error_structure_id`) and full 6+ digit `NORAD_CAT_ID` with legacy TLE overflow guard |
| Source envelopes | Separate standalone research proofs | Offline normalizers matching `source-mpc`, `source-occult`, and `source-celestrak` fixture shapes |

## Limitations and handoff for M6.5.3 (#844)

- **Offline fixtures only:** No live MPC/Horizons, OccultWatcher/IOTA, Gaia, or CelesTrak network retrieval was performed. Real provider adapters require approved retrieval/retention grants, verified terms, and authentic archive receipts before registering an adapter with `evidence_kind="provider"` or `"retained"`.
- **No orbital propagation added:** This adapter normalizes already-dated/propagated tracks and bridges M5 `brief_events.py` / `object_geometry.py`. Full SGP4/Skyfield OMM propagation and Gaia proper-motion occultation solving remain future provider-side dependencies.
- **Linear interpolation precision:** Derived pass crossings (`rise_utc`, `set_utc`, `shadow_entry_utc`, `shadow_exit_utc`) assume piecewise-linear sampling between `PassSampleRow` points; high-cadence sampling is still required for subsecond physical accuracy.
- **Not wired into `default_event_index()`:** Deliberately excluded so `event_index.py` remains untouched and synthetic demo fixtures never leak into default queries.
- **Handoff to M6.5.3 (`#844`):** Register `TransientEventsAdapter` via `register_transient_events_adapter()` or `default_event_index(extra_adapters=...)`. Consume `metadata["sites"][site_id]` together with `event["site_visibility"][site_id]`, honor `predictions_suppressed` / `orbital_status`, surface `uncertainty.shared_path_error` for joint weather/path checks (V4 `#682`), and render `local.local_iso_verbatim` in `America/St_Johns`.

## Reproduction commands

Run from the worktree root using the local Avalon virtualenv (zero network, zero spend):

```sh
PYTHONPATH=poc/map/server:. \
  /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -W ignore::ResourceWarning -m unittest -v \
  poc.map.server.avalon.test_transient_events_adapter \
  poc.map.server.avalon.test_brief_events \
  poc.map.server.avalon.test_event_index \
  poc.map.server.avalon.test_object_geometry \
  poc.map.server.avalon.test_event_catalogue

PYTHONPATH=poc/map/server:. \
  /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m poc.map.server.avalon.test_brief_events --trace \
  | diff - docs/experiments/avalon/event-geometry/brief-events/trace.json
```

All **53 unit tests passed** (`OK`, `0.095 s`) and the pinned M5 `brief_events` trace matched byte-for-byte.
