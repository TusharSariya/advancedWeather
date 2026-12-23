# M6.5.4 · Compare stay, wait and drive with V4

December 23, 2026 · [Issue #845](https://github.com/TusharSariya/advancedWeather/issues/845) · [Parent #821](https://github.com/TusharSariya/advancedWeather/issues/821) · [M6.5.3 event success](../3/README.md) · [M6.4.3 local routing](../../4/3/README.md) · [M6.3.4 weather check schedule](../../3/4/README.md) · [M5 replay #751](../../../m5/v4/replay/README.md) · [Final V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

This experiment adds [`poc/map/server/avalon/v4_live_decision.py`](../../../../../poc/map/server/avalon/v4_live_decision.py), a loopback-guarded `POST /avalon/v4/live-decision` route in [`poc/map/server/avalon/routes.py`](../../../../../poc/map/server/avalon/routes.py), and regression suite [`poc/map/server/avalon/test_v4_live_decision.py`](../../../../../poc/map/server/avalon/test_v4_live_decision.py). It wires the live V4 stay / wait / drive decision engine across common future observing windows using exact rational arithmetic (`Fraction`), integrating M6.5.3 (`v4_event_success.py`, #844), M6.4.3 (`local_routing.py`, #839), and M6.3.4 (`weather_check_schedule.py`, #838) with the existing V4 math modules (`v4_worlds.py`, `v4_margins.py`, `v4_error.py`, `v4_decision.py`). All checks ran offline at **$0 spend** with zero provider requests, zero raw payload commits, and zero private coordinates.

## Inputs and contract (`avalon-v4-live-decision/v1`)

| Component | Source contract | Role in `avalon-v4-live-decision/v1` |
|---|---|---|
| Event-specific success worlds | [`v4_event_success.py`](../../../../../poc/map/server/avalon/v4_event_success.py) (`avalon-v4-event-success/v1`, #844) | Bridges per-world observing outcomes (`continuous_recording`, `scheduled_exposure`, `visual`, `telescope`) via `build_mode_world_table`, preserving `Unknown(0, 1)` tokens |
| Round-trip local routing | [`local_routing.py`](../../../../../poc/map/server/avalon/local_routing.py) (`avalon-local-routing/v1`, #839) | Enforces directed road-graph legs, drive caps, setup/pack-up, return deadlines, and `#836` access preservation with zero straight-line fallback |
| Provider horizon gating | [`weather_check_schedule.py`](../../../../../poc/map/server/avalon/weather_check_schedule.py) (`avalon-weather-check-schedule/v1`, #838) | Stops distant events at zero downloads (`download_permitted: false`, `network_fetches: 0`) and surfaces next useful checks in UTC and `America/St_Johns` |
| V4 exact decision math | [`v4_worlds.py`](../../../../../poc/map/server/avalon/v4_worlds.py), [`v4_margins.py`](../../../../../poc/map/server/avalon/v4_margins.py), [`v4_error.py`](../../../../../poc/map/server/avalon/v4_error.py), [`v4_decision.py`](../../../../../poc/map/server/avalon/v4_decision.py) | Evaluates paired margins across all declared hypotheses (`stationary`, `advected`, `advected-wide`, `strips`), mass ranges, regret, switching hurdle, and simultaneous Hoeffding error allowances |

Utility formula (exact `Fraction` arithmetic via `v4_margins.compare_margins`):

```text
regret = max(0, q_home - q_pi)
U_pi   = q_pi - a*D - b*max(0, D - B) - rho*regret - lambda*W
```

Every output envelope emits `schema_version: "avalon-v4-live-decision/v1"`, `action` (`stay`, `wait`, `drive`, or `abstain`), `recommended_site_id` / `winner_site_id`, `ranked_alternatives`, `paired_margins`, `margin_range`, `limiting_rival`, `pivotal_uncertainty`, `reasons`, `excluded_alternatives`, `unresolved_alternatives`, `weather_schedule_state`, `evidence_kind`, `evidence_separation`, `has_simulation`, `silent_fallback_permitted: false`, `demo_fallback_used: false`, `probability_claim_status: "uncalibrated-withheld"`, `private_coordinates_redacted: true`, and `handoff_targets: ["M6.5.5/#846", "M6.6.2/#847"]`.

All joins use UTC; display mirrors use `America/St_Johns` (reporting `NST`/`NDT` offset and `crosses_local_midnight`). Hard constraints (`access_status` `closed`/`unknown`, drive cap, return deadline, obstructed/unknown viewing direction, unavailable/expired event visibility, late receipt after `decision_cutoff_utc`) are evaluated **before** crowning any winner. Note: a site with `access_status: "unknown"` (`access_unresolved`) is kept in `unresolved_alternatives` rather than `excluded_alternatives`, ensuring it cannot trigger an automatic solo win for `home` and instead forces `action: "abstain"`.

## `#751` opening reversal parity

Executed directly through `evaluate_live_decision(**build_751_opening_request(...))` with zero special-casing inside the decision engine (synthetic simulation, St. John's `home` vs. Whitbourne `drive`, round-trip `D = 1.0 h`, `B = 1.0 h`, `a = 0.08`, `switch_hurdle = 0.15`):

| Case | Late-gap weight range | `Drive - Home` utility bounds (exact) | Tie weight | Error allowance | Adjusted lower | Outcome | Pivotal uncertainty |
|---|---|---|---|---|---|---|---|
| Unknown timing weights | `[0, 1]` | `[-1.08, +0.92]` (`-27/25` to `23/25`) | `0.54` | `0` | `-1.08` | `action: "abstain"` | `timing_weights` |
| Stipulated late weights | `[0.60, 0.80]` | `[+0.12, +0.52]` (`3/25` to `13/25`) | — | `0` | `+0.12` | `action: "abstain"` (`conditional_leader: "drive"`, `clears_switch_hurdle: false`) | `switch_hurdle` |
| Hoeffding sampling control (`4` contrasts, width `2`, `alpha=1/20`, `N=500`) | `[0.60, 0.80]` | `[+0.12, +0.52]` (`3/25` to `13/25`) | — | `0.13239375566353395` | `-0.012393755663533944` | `action: "abstain"` | `sampling_error` |

Cross-check against pinned `poc.map.server.avalon.v4_replay --require-retained`: `unknownMargin: [-1.08, 0.92]`, `conditionalMargin: [0.12, 0.52]`, `tieWeight: 0.54`, `samplingAllowance: 0.13239375566353537` (difference `1.4e-15` arises solely from the `max(|v|)/10^14` outward rounding pad inside `routes.py:_trip_v4_sampling`).

## Fragile abstention & hurdle-gated drive proofs

- **Supported synthetic `drive` wins only after all constraints and hurdle:** With `evidence_kind: "simulation"`, verified `access_status: "verified_open"`, inline `#839` synthetic directed routing (`1800 s` outbound + `1800 s` return within `3600 s` cap and `2027-01-11T03:00:00Z` deadline), clear viewing direction, all four path models agreeing (`stationary`, `advected`, `advected-wide`, `strips`), and `switch_hurdle: 0.15`, `Drive - Home = 23/25 (0.92)` clears the hurdle -> `action: "drive"`, `winner_site_id: "whitbourne"`, `has_simulation: true`.
- **Every tightening immediately revokes the drive win:**
  - Tightening `return_deadline_utc` to `2027-01-11T02:20:00Z` -> `drive` excluded (`return_deadline_exceeded`), win revoked.
  - Tightening `max_outbound_drive_seconds` to `1200` -> `drive` excluded, win revoked.
  - Setting `access_status: "unknown"` -> `drive` placed in `unresolved_alternatives` (`access_unknown`, `access_unresolved`), `action: "abstain"`, `winner_site_id: null`.
  - Setting `access_status: "closed"` -> `drive` excluded, win revoked.
  - Raising `switch_hurdle` to `0.95` (`0.92 < 0.95`) -> `action: "abstain"`, `clears_switch_hurdle: false`.
  - Setting `viewing_direction_status: "obstructed"` -> `drive` excluded, win revoked.
  - Dropping hard worlds (`dropped_worlds_detected: true` or incomplete `member_weights`) -> `action: "abstain"`, `renormalization` refused.
- **Fragile winners abstain (never auto-win for home):** Hypothesis disagreement (`strips` favoring home while other models favor drive), `Unknown(0, 1)` missing mass (`0.5`), missing declared path model (`advected-wide`), and exact `0.0` tie all return `action: "abstain"` with `recommended_site_id: null`.
- **Exact excess drive, regret, and wait penalties:** Verified `D = 2.0 h`, `B = 1.0 h`, `a = 0.08`, `b = 0.10`, `rho = 0.50` -> `Drive - Home = -51/100 (-0.51)` (`action: "stay"`). Verified `wait` policy with `lambda = 0.10`, `W = 1.0 h` -> `Wait - Home = 9/10 (0.90)` (`action: "wait"`).

## Negative cases & verification results (`2026-12-23T21:00:00Z` cutoff)

| Check | Result |
|---|---|
| Distant eclipse via `#838` (`2027-06-01T14:00Z` from `2026-12-23T21:00Z` anchor) | `action: "abstain"`, `weather_schedule_state: "distant"`, `download_permitted: false`, `network_fetches: 0`, `invented_weather: false`, `next_useful_check_local.zone: "NDT"` (`-02:30`) |
| `#844` bridge with unsupported telescope seeing | `action: "abstain"`, `pivotal_uncertainty.kind: "missing_mass"`, `missing_mass: 1.0` |
| Missing scenarios/event_success | `status: "unavailable"`, `action: "abstain"`, `demo_fallback_used: false` |
| Stale or expired weather schedule | `status: "unavailable"` / `"expired"`, `action: "abstain"` |
| Late receipt after `decision_cutoff_utc` | Excluded (`receipt_after_cutoff`), `action: "abstain"` |
| Simulation evidence on `plan_mode: "live_plan"` | Blocked (`simulation_disallowed_for_non_simulation_plan`), `status: "unavailable"`, `action: "abstain"` |
| Privacy & probability guards | `latitude` / raw coordinate pair -> `private_coordinates_forbidden`; `trip_success_probability` -> `uncalibrated_probability_forbidden`; naive timestamp -> `invalid_timestamp` |
| `POST /avalon/v4/live-decision` loopback route | Valid POST `200` (`Cache-Control: no-store`); duplicate JSON key `400`; private coordinate `400`; uncalibrated probability `400`; cross-origin `403` |
| Combined V4 test suite | `51/51` passed (`1` opt-in retained test skipped) in `0.359s` across `test_v4_live_decision.py`, `test_v4_margins.py`, `test_v4_error.py`, `test_v4_decision.py`, `test_v4_event_success.py` |
| Pinned M5 replay (`v4_replay --require-retained`) | Passed: `nativeValues: 1024`, `eligibleByTown: {"st-johns": 116, "whitbourne": 106}`, `pairedMembers: 36`, `earlyPresent: 0`, `missingPresent: 0`, `eventMissingMass: 1`, `providerRequests: 0`, `blockedNetworkAttempts: 0`, `immutableStores: 1` |

## Comparison vs. pinned M5 replay (`#751`)

| Aspect | Pinned M5 replay (`/avalon/trip-v4`, `#751`) | M6.5.4 live V4 decision (`v4_live_decision.py`) |
|---|---|---|
| Weather horizon gating | Not wired | Inline `#838` gate stops distant events at `0` downloads with next check UTC/`America/St_Johns` |
| Road routing & deadlines | Hard-coded fixture travel seconds | Inline `#839` directed road-graph routing with drive caps, return deadlines, and `#836` access preservation |
| Event-class outcomes | Fixed opening/fixture evidence | Bridges `#844` `evaluate_event_success` modes and preserves `Unknown(0, 1)` tokens |
| Unknown access handling | Policy marked unresolved | `access_unknown`/`access_unresolved` kept in `unresolved_alternatives`, preventing solo `home` win |
| Output contract | Replay-specific JSON | Unified `avalon-v4-live-decision/v1` envelope with `action`, `pivotal_uncertainty`, `excluded_alternatives`, `unresolved_alternatives`, `m5_comparison`, and ADR 0002 separation fields |

## Limitations and handoff to M6.5.5 (#846) and M6.6.2 (#847)

- **No calibrated trip-success percentages:** `probability_claim_status` is fixed at `"uncalibrated-withheld"`. Simulation scenarios (`has_simulation: true`) are strictly separated from `provider` / `retained` live plans.
- **Offline verification only:** No live weather fetches, live OSRM server queries, raw payloads, or field verification were executed in this task.
- **Handoff to M6.5.5 (#846):** Consume `POST /avalon/v4/live-decision` (`avalon-v4-live-decision/v1`) directly in the UI to render `action`, `recommended_site_id`, `ranked_alternatives`, `paired_margins`, `margin_range`, `pivotal_uncertainty`, `reasons`, `excluded_alternatives`, `unresolved_alternatives`, and `weather_schedule.next_useful_check_local` alongside clear simulation/uncalibrated badges.
- **Handoff to M6.6.2 (#847):** Reuse `evaluate_live_decision` and `build_751_opening_request` for end-to-end acceptance checks covering distant eclipse zero-fetch abstention, `#751` opening reversal parity, and hurdle-gated synthetic drive revocation.

## Reproduce locally

Run from the repository root using the offline `uv` cache:

```sh
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest \
    poc/map/server/avalon/test_v4_live_decision.py \
    poc/map/server/avalon/test_v4_margins.py \
    poc/map/server/avalon/test_v4_error.py \
    poc/map/server/avalon/test_v4_decision.py \
    poc/map/server/avalon/test_v4_event_success.py \
    -v

PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.avalon.v4_replay --require-retained

git diff --check ce7e71dfe92b453ce6a8014ffa2fc8005bf41be4..HEAD
```
