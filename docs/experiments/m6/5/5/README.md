# M6.5.5 · Recompute at departure and en route

December 23, 2026 · [Issue #846](https://github.com/TusharSariya/advancedWeather/issues/846) · [Parent #821](https://github.com/TusharSariya/advancedWeather/issues/821) · [M6.5.4 live V4 decision](../4/README.md) · [M5 replay #751](../../../m5/v4/replay/README.md) · [Final V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

This experiment adds [`poc/map/server/avalon/v4_live_recompute.py`](../../../../../poc/map/server/avalon/v4_live_recompute.py), a loopback-guarded `POST /avalon/v4/recompute` route in [`poc/map/server/avalon/routes.py`](../../../../../poc/map/server/avalon/routes.py), and regression suite [`poc/map/server/avalon/test_v4_live_recompute.py`](../../../../../poc/map/server/avalon/test_v4_live_recompute.py). It implements departure and legal-parked-stop V4 recomputation (`avalon-v4-recompute/v1`) offering explicit `recheck`, `delayed_departure`, `continue`, and `return` choices using only updates actually received by each decision instant (ADR 0001 measurability), retaining the immutable prior decision chain for audit, and explaining every change between revisions via structured `revision_diff` output. All checks ran offline at **$0 spend** with zero provider requests, zero raw payload commits, and zero private coordinates.

## Inputs and contract (`avalon-v4-recompute/v1`)

| Component | Source module | Role in `avalon-v4-recompute/v1` |
|---|---|---|
| Initial decision snapshot | [`v4_live_decision.py`](../../../../../poc/map/server/avalon/v4_live_decision.py) (`avalon-v4-live-decision/v1`, #845) | Frozen via `freeze_decision(...)` with deterministic `decision_sha256`; also evaluates `home_departure` options over the common window |
| Cutoff-frozen receipt history | [`recheck_history.py`](../../../../../poc/map/server/avalon/recheck_history.py) (#734) | Excludes late receipts, missing receipts, expired records, and clock conflicts strictly at `decision_cutoff_utc` |
| Adaptive parked-stop replay | [`v4_adaptive.py`](../../../../../poc/map/server/avalon/v4_adaptive.py) (#747) | Compares the predeclared signal rule against best fixed same-stop and original-plan baselines using exact `Fraction` burdens |
| Immutable fixture inputs | [`docs/experiments/avalon-recheck/histories/simulated.json`](../../../avalon-recheck/histories/simulated.json) | Pinned synthetic `#751` parked-stop history records (`branch-cloud`) with explicit `issued`, `published`, `receipt`, `parentReceipts`, and `expires` timestamps |

Core guarantees enforced on every call:

1. **Four explicit choices across two legal stages:** `home_departure` (`location_status: "home" | "origin"`) exposes `recheck` and `delayed_departure` alongside `stay`/`drive` (`continue` and `return` marked unavailable as `not_yet_en_route`). `parked_stop` (`location_status: "legal_parked_stop" | "parked_stop" | "parked"`) exposes `recheck`, `continue`, and `return` (`delayed_departure` marked unavailable as `already_at_parked_stop`). Any unparked or driving status (`driving`, `en_route_unparked`, `unparked`, `moving`, `illegal_stop`, `shoulder`) is rejected with `unparked_en_route_recheck_forbidden`.
2. **Measurability:** Signal resolution inspects ONLY `recheck_history.DecisionHistory` frozen at `decision_cutoff_utc`, `previous_snapshot`, and the declared `signals` lookup. `action_map` must explicitly declare fallback actions for `stale`, `absent`, and `uninformative`. Latent world draws and future openings are never inspected at choice time (`measurable_policy.depends_only_on_received_history: true`, `latent_outcomes_inspected_at_choice: false`).
3. **Immutable hash-chained prior decisions:** Recomputing from `D0` at `t1 >= t0` verifies `D0.decision_sha256`, never mutates `D0`, and returns a new linked revision `D1` with `parent_decision_id: D0.decision_id`, `prior_decision_sha256: D0.decision_sha256`, `prior_decision_preserved: true`, `revision_index: D0.revision_index + 1`, `prior_snapshot`, and a structured `revision_diff` (cutoff delta, received/late/expired snapshot deltas, signal change, action change, margin range delta, drive/wait hour deltas, route/constraint changes, and human-readable `explanation`). `verify_decision_chain([D0, D1, ...])` verifies unbroken links, monotonic cutoffs, and tamper resistance.
4. **ADR 0001 & ADR 0002 guards:** All joins use UTC; display mirrors use `America/St_Johns` (`NST`/`NDT`). Simulation evidence is blocked on `plan_mode: "live_plan"`. `silent_fallback_permitted` is always `false`, `demo_fallback_used` is always `false`, `probability_claim_status` is always `"uncalibrated-withheld"`, private coordinates are rejected, and uncalibrated probability claim keys are rejected.

## Measurability & late-update proofs

### Identical received histories imply identical actions

Across distinct hidden future worlds (`early` vs. `late` opening from `#682`/`#751`) with identical received signal histories (`informative`, `late`, `absent`, `uninformative`, `expired`), `v4_live_recompute.py` produced 100% identical values for `signal`, `action`, `desired_action_from_signal`, `fallback_applied`, `recommended_site_id`, `drive_hours`, `drive_hours_exact`, `wait_hours`, and `wait_hours_exact`. In the pooled two-world replay, `adaptive_comparison.all_worlds_same_action` is `true` across both hidden worlds.

### Late update cannot rewrite the initial recommendation (`2026-12-23T21:00:00Z`)

On the St. John's / Whitbourne `home_departure` replay anchored at `2026-12-23T21:00:00Z`:

- `D0` is frozen at `2026-12-23T21:00:00Z` with `action: "abstain"`, `signal: "stale"`, `margin_range: [-0.25, 0.40]`.
- Replaying at `2026-12-23T21:00:00Z` with an update (`whb-update-2105`) whose receipt is `2026-12-23T21:05:00Z` excludes it (`exclusions_by_kind.late: ["whb-update-2105"]`), resolves `signal: "absent"`, selects `action: "recheck"`, and leaves `D0` byte-for-byte unchanged.
- Recomputing at `2026-12-23T21:10:00Z` admits `whb-update-2105`, emits linked revision `D1` (`revision_index: 1`, `parent_decision_id == D0.decision_id`, `prior_decision_sha256 == D0.decision_sha256`, `action: "delayed_departure"`, `recommended_site_id: "whitbourne"`, `decision_cutoff_local.zone: "NST"`), preserves `D0` unchanged, and records `revision_diff.cutoff_changed.elapsed_seconds: 600.0`, `added_snapshot_ids: ["whb-update-2105"]`, `signal_changed: true`, and `action_changed.changed: true`.
- Mutating `D0["action"]` after freezing immediately raises `prior_decision_tampered` in both `verify_decision_chain` and `resolve_recompute_payload`.

## `#751` synthetic parked-stop parity (`build_751_parked_stop_request`)

Parameters match [`routes.py`](../../../../../poc/map/server/avalon/routes.py) `_trip_v4_adaptive`: `approach_drive_hours = 1/5` (`0.20 h`), stop dwell `01:09Z..01:15Z` (`1/10 = 0.10 h`), `prices = {preferred_drive_hours: 1, drive: 0.08, excess: 0, wait: 0.05, regret: 0}`, `early`/`late` world weights `1/2` each.

| Qualifier | Resolved signal | Chosen action | Total drive (exact) | Stop wait (exact) | Exclusions | Best same-stop / original | `recheck` vs `continue` / `return` | `recheck` vs `home` |
|---|---|---|---|---|---|---|---|---|
| `informative` | `opening-update` | `continue` | `1/1` (`1.00 h`) | `1/10` (`0.10 h`) | none | `['continue']` / `['home']` | `[0.0, 0.0]` / `[0.452, 0.452]` | `[-0.085, -0.085]` |
| `late` | `stale` | `return` | `2/5` (`0.40 h`) | `1/10` (`0.10 h`) | `late: ['cloud-revision']` | `['continue']` / `['home']` | `[-0.452, -0.452]` / `[0.0, 0.0]` | `[-0.537, -0.537]` |
| `absent` | `absent` | `return` | `2/5` (`0.40 h`) | `1/10` (`0.10 h`) | none | `['continue']` / `['home']` | `[-0.452, -0.452]` / `[0.0, 0.0]` | `[-0.537, -0.537]` |
| `uninformative` | `uninformative` | `return` | `2/5` (`0.40 h`) | `1/10` (`0.10 h`) | none | `['continue']` / `['home']` | `[-0.452, -0.452]` / `[0.0, 0.0]` | `[-0.537, -0.537]` |
| `expired` | `stale` | `return` | `2/5` (`0.40 h`) | `1/10` (`0.10 h`) | `expired: ['cloud-initial', 'cloud-revision']` | `['continue']` / `['home']` | `[-0.452, -0.452]` / `[0.0, 0.0]` | `[-0.537, -0.537]` |

Cross-check against pinned `poc.map.server.avalon.v4_replay --require-retained`: `stopActions: {"absent": "return", "late": "return", "received": "continue", "uninformative": "return"}`, `opening: {"unknownMargin": [-1.08, 0.92], "conditionalMargin": [0.12, 0.52], "tieWeight": 0.54, "samplingAllowance": 0.13239375566353537}`, `retained: {"nativeValues": 1024, "eligibleByTown": {"st-johns": 116, "whitbourne": 106}, "pairedMembers": 36, "eventMissingMass": 1}`, `providerRequests: 0`, `blockedNetworkAttempts: 0`, `immutableStores: 1`.

## Comparison vs. pinned M5 replay (`#751`)

| Aspect | Pinned M5 replay (`/avalon/trip-v4`, `#751`) | M6.5.5 recompute (`v4_live_recompute.py`) |
|---|---|---|
| Decision chain immutability | Stateless single-shot replay | Hash-chained `D0 -> D1 -> D2` with `decision_sha256`, `parent_decision_id`, `prior_decision_sha256`, `prior_decision_preserved`, and `verify_decision_chain` |
| Revision explanation | Not emitted | Structured `revision_diff` covering cutoff delta, added/late/expired snapshots, signal/action/margin/drive/wait deltas, and prose `explanation` |
| Explicit choices | Stop branches only (`continue`/`return`) | All four explicit choices (`recheck`, `delayed_departure`, `continue`, `return`) with stage availability flags |
| Illegal driving recheck | Not enforced | Rejects `driving`, `unparked`, `moving`, `illegal_stop`, and `shoulder` with `unparked_en_route_recheck_forbidden` |
| Return-deadline / access breach | Static feasibility check | Forces unconditional costed `return` (`fallback_applied: true`, exact `fallback_reason`) |
| HTTP surface | Read-only replay endpoint | Loopback-guarded `POST /avalon/v4/recompute` (`Cache-Control: no-store`, unique-key JSON, origin check) |

## Negative cases & verification results

- **All 39 unit, integration, and HTTP regression tests passed in `0.163s`** across `test_v4_live_recompute.py` (13 tests), `test_v4_adaptive.py` (5 tests), `test_v4_live_decision.py` (14 tests), and `test_recheck_history.py` (7 tests).
- Verified negative guards: unparked/driving en-route check (`400 unparked_en_route_recheck_forbidden`), return-deadline violation forcing `return`, `closed`/`unknown` access on `continue` forcing `return`, missing fallback signals (`missing_fallback_signals`), non-monotonic cutoff (`non_monotonic_cutoff`), tampered prior decision (`prior_decision_tampered`), simulation on `live_plan` (`simulation_disallowed_for_non_simulation_plan`), private coordinates (`400 private_coordinates_forbidden`), uncalibrated probability claim (`400 uncalibrated_probability_forbidden`), duplicate JSON keys (`400 malformed_json`), and cross-origin POST (`403`).

## Limitations and handoff to M6.6.3 (#848)

- **No calibrated trip-success percentages:** `probability_claim_status` is fixed at `"uncalibrated-withheld"`. Simulation scenarios (`has_simulation: true`) are strictly separated from `provider` / `retained` live plans.
- **Offline verification only:** No live weather fetches, live OSRM server queries, raw payloads, or field verification were executed in this task.
- **Single-stop adaptive horizon:** `parked_stop` models one predeclared legal turnout per recompute revision; multi-stop chaining composes sequentially via `D0 -> D1 -> D2` using `prior_decision`.
- **Handoff to M6.6.3 (#848):** Wire `POST /avalon/v4/recompute` (`avalon-v4-recompute/v1`) and `verify_decision_chain` into the end-to-end M6.6.3 acceptance flow covering immutable `D0 -> D1` updates, identical-history measurability checks, explicit `recheck`/`delayed_departure`/`continue`/`return` rendering, and stale/late/absent fallback verification.

## Reproduce locally

Run from the repository root using the offline `uv` cache:

```sh
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest \
    poc/map/server/avalon/test_v4_live_recompute.py \
    poc/map/server/avalon/test_v4_adaptive.py \
    poc/map/server/avalon/test_v4_live_decision.py \
    poc/map/server/avalon/test_recheck_history.py \
    -v

PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.avalon.v4_replay --require-retained

git diff --check b414f1a0a73af824ec0ebd53d82a7252e3ad93da..HEAD
```
