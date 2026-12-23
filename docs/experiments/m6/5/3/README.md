# M6.5.3 · Evaluate event-specific observing success

December 23, 2026 · [Issue #844](https://github.com/TusharSariya/advancedWeather/issues/844) · [Parent #821](https://github.com/TusharSariya/advancedWeather/issues/821) · [M6.5.2 scenarios](../2/README.md) · [M5 replay #751](../../../m5/v4/replay/README.md) · [Final V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

This experiment adds [`poc/map/server/avalon/v4_event_success.py`](../../../../../poc/map/server/avalon/v4_event_success.py), a loopback-guarded `POST /avalon/v4/event-success` route in [`poc/map/server/avalon/routes.py`](../../../../../poc/map/server/avalon/routes.py), and regression suite [`poc/map/server/avalon/test_v4_event_success.py`](../../../../../poc/map/server/avalon/test_v4_event_success.py). It translates site-specific visibility intervals from all M6.2 event adapters and matched directional weather scenarios (`v4_live_scenarios.py`) into V4 observing-success evaluations across four distinct observing modes (`continuous_recording`, `scheduled_exposure`, `visual`, `telescope`), preserving timing uncertainty and optical uncertainty so a short opening can support a recording yet miss a fixed exposure, and unsupported optics yield `unknown` (`Unknown(0, 1)`) only for the affected mode. All checks ran offline at **$0 spend** with zero provider requests, zero raw payload commits, and zero private coordinates.

## Inputs and contract (`avalon-v4-event-success/v1`)

| Component | Source contract | Role in `avalon-v4-event-success/v1` |
|---|---|---|
| Weather & directional scenarios | [`v4_live_scenarios.py`](../../../../../poc/map/server/avalon/v4_live_scenarios.py) (`avalon-v4-live-scenarios/v1`, #842) | Native 64-member (`member-00..member-63`) matched directional cloud/terrain intervals, `access_status` kept independent from sky clearance |
| Event visibility (all M6.2 adapters) | [`planets_moon_adapter.py`](../../../../../poc/map/server/avalon/planets_moon_adapter.py), [`eclipse_adapter.py`](../../../../../poc/map/server/avalon/eclipse_adapter.py), [`shower_deepsky_adapter.py`](../../../../../poc/map/server/avalon/shower_deepsky_adapter.py), [`transient_events_adapter.py`](../../../../../poc/map/server/avalon/transient_events_adapter.py), [`aurora_adapter.py`](../../../../../poc/map/server/avalon/aurora_adapter.py) | Site-specific visibility intervals, gaps, uncertainty bounds, safety gates, and provenance for `planets`, `moon_dark_sky`, `eclipse`, `meteor_shower`, `deep_sky`, `custom`, `comet`, `occultation`, `satellite_pass`, and `aurora` |
| Exposure & detection engines | [`v4_exposures.py`](../../../../../poc/map/server/avalon/v4_exposures.py), [`v4_detection.py`](../../../../../poc/map/server/avalon/v4_detection.py), [`v4_worlds.py`](../../../../../poc/map/server/avalon/v4_worlds.py) | Exact piecewise clearance, `score_recording`, `choose_exposure`, `score_exposure`, optional `evaluate_detection_episode` physics bridge, and `JointWorlds` bridge for M6.5.4 (#845) |

All joins use UTC; display mirrors use `America/St_Johns` with explicit `crosses_local_midnight` flags. Every evaluation emits `evidence_kind`, `evidence_separation`, `silent_fallback_permitted: false`, `demo_fallback_used: false`, `probability_claim_status: "uncalibrated-withheld"`, `private_coordinates_redacted: true`, and `handoff_target: "M6.5.4/#845"`.

## Observing modes and event-class guards

| Mode | Evaluation rule | Critical invariant |
|---|---|---|
| `continuous_recording` | `v4_exposures.score_recording(clear, session, recording_duration_seconds)` | Passes if any uninterrupted supported opening inside the usable session meets the required duration |
| `scheduled_exposure` | `v4_exposures.choose_exposure(...)` + `score_exposure(clear, session, exposure_duration_seconds, choice)` | Evaluates only the predeclared fixed or causally triggered interval; same short opening can pass recording (`1.0`) and fail fixed exposure (`0.0`) |
| `visual` | Visibility + clearance + visual contrast gate | Independent from telescope seeing/turbulence or dew margin |
| `telescope` | Visibility + clearance + contrast + independently qualified seeing/blur + dew margin | Missing/unqualified seeing or unsupported dew yields `status: "unknown"` (`quality: null`, `Unknown(0, 1)`) without collapsing to `0.0` or corrupting other modes |

| Event class | Adapter guard enforced in `v4_event_success.py` |
|---|---|
| `planets`, `moon_dark_sky` | Gap-safe: interior/leading/trailing gaps stay explicit `unavailable`/`unknown` with `interpolation_suppressed_across_gaps: true` |
| `eclipse` (solar) | Mandatory NASA `safety_notice` (`ISO 12312-2`) always attached; `protection_supported != true` yields `unknown` (`solar-protection-unsupported`); partial site never inherits totality (`partial_site_cannot_satisfy_totality`) |
| `eclipse` (lunar) | Visible intervals clipped strictly at local `moonrise_utc`/`moonset_utc`; post-moonset intervals retained in `unavailable_intervals` with `reason: "after_moonset"` |
| `aurora` | `forecast_target_utc` vs. `arrival_plus_setup_utc` gate rejects `22:00Z` target for `23:10Z` setup (`forecast_expired_before_setup`); `native_zero` (`0`) stays strictly distinct from `missing` (`None`); metric strictly attributed as `noaa_swpc_ovation_probability_pct` |
| `occultation`, `satellite_pass`, `comet` | Verbatim subsecond timing preserved (`precision_seconds`, exact `Fraction` offsets); strict site isolation (`missing_site_track`); expired orbital elements or pre-epoch satellite windows suppress all predictions (`orbital_elements_expired`); `shared_path_error` preserved |
| `meteor_shower`, `deep_sky`, `custom` | `zhr_is_guaranteed_rate: false` and `observed_rate_status: "uncalibrated_reference_only"`; single canonical `event_id` preserved across local midnight (split IDs rejected); missing Moon ephemeris keeps `moon_separation_status: "unknown"` |

## Test results and acceptance checks

| Check | Result |
|---|---|
| Short opening splits recording vs. fixed exposure | Verified for both shifted opening (`01:05Z–01:07Z` vs. `01:10Z` start) and shorter-than-exposure opening (`90 s` opening, `60 s` recording `pass`, `180 s` fixed exposure `fail`) |
| Unsupported optics isolated to `telescope` | Missing/unqualified seeing, unsupported seeing, unsupported dew, and missing dew margin each yield `telescope: unknown` (`quality: null`, `Unknown(0, 1)` in `v4_worlds.join_worlds`) while `visual`, `continuous_recording`, and `scheduled_exposure` remain `pass` |
| Causal trigger isolation | Observation received after check time (`01:06Z` vs. `01:05Z` check) cannot trigger `scheduled_exposure` (`no usable trigger` → `fail`) |
| Event-class safety & timing guards | Solar partial/totality + NASA notice, solar protection gate, lunar moonset clipping, aurora `22:00Z` vs. `23:10Z` + native zero vs. missing, occultation subsecond precision/uncertainty/site isolation/orbital expiry, meteor shower ZHR honesty + single midnight ID, and planets gap safety all pass |
| 64-member `#751`-style integration & `v4_worlds` bridge | `mass.total = 1/1`, `renormalization_applied: false`, `member_identity_preserved: true`, `build_mode_world_table` produces valid 64-world `JointWorlds` |
| Negative cases (`2026-12-23T21:00:00Z` cutoff) | Late receipt (`receipt_after_cutoff`), missing event visibility (`unknown`), simulation weather on `provider` live plan (`simulation_disallowed_for_non_simulation_plan`), private coordinate keys (`private_coordinates_forbidden`), and uncalibrated probability claim keys (`uncalibrated_probability_forbidden`) all fail cleanly without fallback |
| `v4_detection.detect` bridge | `evaluate_detection_episode` runs exact physics-level detection with ADR 0002 envelope |
| Loopback route `POST /avalon/v4/event-success` | Valid POST returns `200`; duplicate JSON keys return `400`; private coordinate key returns `400`; cross-origin POST returns `403` |
| Combined regression suite | `39/39` tests passed across `test_v4_event_success.py`, `test_v4_exposures.py`, `test_v4_detection.py`, and `test_v4_live_scenarios.py` (including local immutable `m5-wn3.sqlite` parity test) |

## Comparison vs. pinned M5 replay (`#751`)

| Aspect | Pinned M5 replay (`#751`) | M6.5.3 event-specific evaluator (`v4_event_success.py`) |
|---|---|---|
| Observing modes | Single clear-sky fraction summary | Four distinct modes (`continuous_recording`, `scheduled_exposure`, `visual`, `telescope`) with independent optical & timing gates |
| Event gating | No unified M6.2 event-class visibility adapter integration | All 6 M6.2 event adapters normalized with class-specific safety, gap, expiry, and precision guards |
| Short openings | Indistinguishable from fixed exposures | Exact `v4_exposures` interval replay splits recording (`pass`) from missed fixed exposure (`fail`) |
| Missing/unsupported optics | Risk of collapsing missing support into failure or ignoring mode differences | Preserved as explicit `unknown` / `Unknown(0, 1)` only for the affected mode |
| Probability & fallback policy | Replay-scoped | Fixed-denominator un-renormalized masses (`1/1`), `silent_fallback_permitted: false`, `probability_claim_status: "uncalibrated-withheld"` |

## Limitations and handoff to M6.5.4 (#845)

- **No calibrated probabilities or trip recommendations:** Every evaluation emits `probability_claim_status: "uncalibrated-withheld"`. Outputs distinguish provider/retained evidence from simulations and do not assert calibrated trip-success percentages.
- **Offline fixture/retained inputs only:** No live provider fetches, raw payloads, or field verification were executed in this task. Weather-to-seeing calibration and live GOES imagery/DQF remain open research dependencies.
- **World-table enumeration:** `build_mode_world_table` returns `v4_worlds.JointWorlds` per mode without eagerly enumerating `.completions()`. Downstream M6.5.4 (#845) should evaluate home/wait/abstain dominance and uncertainty bounds directly from per-world outcomes and `.unknown_weight()`.
- **Access separation:** `access_status` is preserved on every site and world output and is never upgraded to open by clear weather or darkness.

## Reproduce locally

Run from the repository root with the offline `uv` cache:

```sh
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest \
    poc/map/server/avalon/test_v4_event_success.py \
    poc/map/server/avalon/test_v4_exposures.py \
    poc/map/server/avalon/test_v4_detection.py \
    poc/map/server/avalon/test_v4_live_scenarios.py \
    -v

git diff --check fb99bc9c70ef9f256dc218b8a65a0dcd6760de2e..HEAD
```
