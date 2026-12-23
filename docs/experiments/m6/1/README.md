# M6.1 Epic Integration · Select an event and carry one plan through Avalon

December 23, 2026 · [Epic #817](https://github.com/TusharSariya/advancedWeather/issues/817) · Children: [#822](https://github.com/TusharSariya/advancedWeather/issues/822) · [#825](https://github.com/TusharSariya/advancedWeather/issues/825) · [#826](https://github.com/TusharSariya/advancedWeather/issues/826) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `8754021e4bfd44d249198d177794303ae88a2b62` (`origin/master`, containing merged `#822`, `#825`, and `#826`).
Cost: **$0 spend**, offline/local inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

This report documents the combined M6.1 epic integration verification exercising all three child work packages together on **one shared `ObservingPlanStore`** (`avalon-observing-plan/v1`):

- **M6.1.1 ([#822](https://github.com/TusharSariya/advancedWeather/issues/822), [report](1/README.md)):** [`observing_plan.py`](../../../../poc/map/server/avalon/observing_plan.py) / [`observing_plan.mjs`](../../../../poc/map/server/avalon/observing_plan.mjs) — versioned schema, canonical SHA-256 `revision`, strict RFC 3339 / `America/St_Johns` DST validation, receipt/freshness evaluator, and `createObservingPlanStore`.
- **M6.1.2 ([#825](https://github.com/TusharSariya/advancedWeather/issues/825), [report](2/README.md)):** [`plan_entry.mjs`](../../../../poc/map/server/avalon/plan_entry.mjs) — `"Plan an observation"` entry point, category/plan-kind filters, explicit `#739` replay isolation, `AbortController` + monotonic `requestSeq` out-of-order response guard, and cross-view invalidation broadcast.
- **M6.1.3 ([#826](https://github.com/TusharSariya/advancedWeather/issues/826), [report](3/README.md)):** [`plan_binding.mjs`](../../../../poc/map/server/avalon/plan_binding.mjs) — GPS failure tracking, separate origin vs. observing site assignment, in-memory-only coordinate privacy guard, trip preferences / mode binding, and lossless V4 settings bridge.

The combined integration suite [`test_m6_epic1_integration.mjs`](../../../../poc/map/server/avalon/test_m6_epic1_integration.mjs) now passes **10 / 10 checks (0 failed, 0 todo)** — including the 3 cross-module integration defect fixes and byte-for-byte SHA-256 revision parity with Python FastAPI `POST /avalon/observing-plan/validate`. Preserving `plan_binding.mjs`'s default `"St. John’s"` (U+2019) origin label during browser target switches also uncovered and fixed a Unicode `canonicalJson` parity bug in `observing_plan.mjs` (now matching Python's `json.dumps(..., ensure_ascii=True)` byte-for-byte).

## Inputs and evidence separation (ADR 0002)

| Input | `evidence_kind` | Dates / Window (UTC) | Status in combined test |
|---|---|---|---|
| `moon-dark-sky-dec-2026` (bundled Horizons lunar reference) | `retained` | `2026-12-23T00:00:00Z`–`03:00:00Z`; expires `2026-12-29T18:11:12Z` | `ready` at `2026-12-22T23:30:00Z`; `expired` (`snapshot_expired`) at `2026-12-31T00:00:00Z`; `unavailable` (`no_eligible_receipts`) with late receipt `23:45:00Z` |
| `jupiter-replay-739` (`wn3-360-lead-pin`, explicit opt-in) | `retained` | Init `2026-12-22T18:00:00Z`; receipt `2026-12-23T03:36:28.113539Z`; expires `2026-12-30T03:22:10Z` | Excluded from `upcoming`/`tonight`/`custom`; requires `explicitReplayConfirmed: true`; `ready` at `2026-12-23T21:00:00Z`; `expired` at `2026-12-31T00:00:00Z` |
| `jupiter-jan-2027` (bundled Horizons reference, no expiry) | `simulation` | `2027-01-10T01:30:00Z`–`02:00:00Z`; `expires_utc: null` | Explicitly `stale` (`missing_expires`); refuses fresh decision binding |
| `missing-provider-check` | `unknown` | `2026-12-23T21:00:00Z`–`23:00:00Z` | Explicitly `unavailable` (`provider_unavailable`); zero silent fallback |
| Synthetic session GPS & manual map pins | In-memory only (not serialized) | Fix `2026-12-22T23:29:00Z` | Redacted as `session-alias` / `session-pin`; verified absent from plan JSON, emitted events, and validation bodies |
| Newfoundland midnight & DST fixtures (`America/St_Johns`) | Synthetic RFC 3339 timing vectors | Crossing `2026-12-23T23:30-03:30`–`2026-12-24T01:30-03:30`; fall-back `2026-11-01T01:30:00`; spring-forward `2026-03-08T02:30:00` | Midnight crossing round-trips (`crosses_local_midnight: true`); ambiguous/nonexistent DST wall times fail closed |

All evidence classes remain explicitly labeled: `retained` vs. `simulation` vs. `unknown`. `silent_fallback_permitted` is always `false`, and `probability_claim_status` defaults to `"uncalibrated-withheld"` (passing `"calibrated"` throws `PlanValidationError`). No raw provider payloads, API keys, private coordinates, personal routes, or uncalibrated trip-success percentages are emitted or committed.

## Epic acceptance verification

| Epic #817 check | Evidence in combined integration run | Status |
|---|---|---|
| Changing target invalidates previous decision across Map, Compare, and Trip | `test_m6_epic1_integration.mjs` (`target change via #825 invalidates bound Map, Compare, and Trip decisions across #822 and #826`): switching `moon-dark-sky-dec-2026` → explicit `jupiter-replay-739` → simulated `jupiter-jan-2027` clears `store.getViewDecision`, `binding.getViewScore`, and fails `entry.checkViewBinding` with `stale_revision` on all 3 views. | **Pass** |
| Changing time/cutoff invalidates previous decision across Map, Compare, and Trip | `time/cutoff change invalidates all three views; midnight crossing & DST rules enforced`: shifting end time by 30 minutes invalidates all 3 views; ambiguous/gap DST wall times reject without mutating the active plan. | **Pass** |
| Destination change preserves origin and clears old scores; denied GPS allows manual pin | `destination change preserves origin (public & redacted session alias), clears old scores, and bridges V4 settings`: denied GPS preserves `state: "denied"` with null accuracy/fixTime, manual pin updates destination while keeping `origin_ref` intact, clears all 3 views, and bridges V4 settings losslessly. | **Pass** |
| Out-of-order response race cancels and discards superseded response | `out-of-order response race cancels and discards target A even when A resolves AFTER B`: `signalA.aborted === true`, late A returns `{ok: false, ignored: true, reason: "superseded_response"}`, and B's revision and all 3 view decisions survive intact on the shared store. | **Pass** |
| Repeat with expired source; no stale recommendation survives; compare vs. `#739` replay | `expired source invalidation, #739 replay separation, late receipts, and ADR 0002 safeguards`, plus regression checks `destination change after expired #825 plan keeps expired status and as_of_utc` and `destination change after late-receipt #825 plan keeps unavailable status and receipt audit`: expired Moon (`2026-12-31T00:00:00Z`), expired `#739` replay, and late-receipt `unavailable` states all survive subsequent `plan_binding` destination edits. Implicit `#739` replay is rejected (`implicit_replay_forbidden`). | **Pass** |
| Target switch preserves bound origin and constraints | `target change via #825 preserves bound session origin and constraints without leaking coordinates`: switching target via `plan_entry.mjs` preserves redacted `session-alias` `origin_ref` and `constraints.setup_minutes: 45`, clears a stale `return_deadline_utc` preceding the new cutoff, and keeps raw coordinates strictly in session memory. | **Pass** |
| Zero private coordinate leakage & cross-language parity | `privacy invariant & Python FastAPI /avalon/observing-plan/validate revision parity`: exact synthetic coordinates never appear in serialized plan JSON, emitted events, or validation payloads; Python `POST /avalon/observing-plan/validate` returns identical SHA-256 `revision` and `evidence_status`. | **Pass** |
| Separate provider/retained evidence from simulated evidence (ADR 0002) | `moon-dark-sky-dec-2026` & `jupiter-replay-739` (`retained`), `jupiter-jan-2027` (`simulation` / `stale`), `missing-provider-check` (`unknown` / `unavailable`). Zero silent fallback and zero uncalibrated probability claims. | **Pass** |

## Comparison vs. pinned M5 replay (`#739`)

Verified directly in this worktree against [`docs/experiments/m5/v4/replay/README.md`](../../m5/v4/replay/README.md) with `poc.map.server.avalon.v4_replay --require-retained` (offline `uv`, exit `0`):

| Metric | Pinned M5 replay (`#739`) | Combined run (this worktree) |
|---|---|---|
| Native WeatherNext 3 values | 1,024 | 1,024 |
| Eligible town-hours (St. John's / Whitbourne) | 116 / 106 (of 128) | 116 / 106 (of 128) |
| Paired members | 36 (of 64) | 36 (of 64) |
| Values at init (`earlyPresent`) / missing rev (`missingPresent`) | 0 / 0 | 0 / 0 |
| `eventMissingMass` | 1 | 1 |
| Opening unknown / conditional margin | `[-1.08, 0.92]` / `[0.12, 0.52]` | `[-1.08, 0.92]` / `[0.12, 0.52]` |
| Tie weight / sampling allowance | `0.54` / `0.13239375566353537` | `0.54` / `0.13239375566353537` |
| Cold / warm latency (ms) | `361.85` / `257.10–260.83` (this run) | `immutableStores: 1`, `blockedNetworkAttempts: 0` |
| Provider requests / bytes | `0` / `0` | `0` / `0` |

**What changed from M5 to M6.1:** M5 keeps map selection, event examples, V4 settings, and the hardcoded `#739` replay disconnected. M6.1 unifies plan identity behind one `avalon-observing-plan/v1` SHA-256 `revision` on a shared `ObservingPlanStore`, isolates `#739` behind explicit opt-in (`plan_kind: "pinned-replay"`, `explicit_selection: true`), enforces strict ADR 0001 UTC/`America/St_Johns` DST validation, cancels out-of-order target requests, keeps GPS/custom coordinates strictly in session memory, and enforces ADR 0002 no-fallback / no-uncalibrated-probability rules.

## Verification results

All checks ran locally in `/Users/tusharsariya/Projects/advancedWeather-817-m6` with zero outbound network access and $0 spend:

| Command / Suite | Result |
|---|---|
| `test_m6_epic1_integration.mjs` (Node v26.5.0) | **10 passed, 0 failed, 0 todo** (part of 36/36 combined run below) |
| `test_observing_plan.mjs`, `test_plan_entry.mjs`, `test_plan_binding.mjs` (Node v26.5.0) | **23 passed, 0 failed, 0 skipped** (part of 36/36 combined run below) |
| `test_plan_entry_browser.mjs` (offline Playwright, 1366 px & 320 px) | **3 / 3 passed** (`1366px`: 6.7 s, `320px`: 2.3 s, total 10.0 s) |
| Combined Node + browser command (all 5 suites) | **36 passed, 0 failed, 0 skipped, 0 todo** (10.0 s) |
| `poc.map.server.avalon.test_observing_plan` (Python 3.14 venv) | **11 / 11 passed** (0.092 s) |
| `poc.map.server.avalon.v4_replay --require-retained` (offline `uv`) | **Exit 0**, `immutableStores: 1`, `blockedNetworkAttempts: 0`, `providerRequests: 0`, `providerBytes: 0` |

## Resolved cross-module defects and remaining limitations

Running `#822`, `#825`, and `#826` together on a single shared `ObservingPlanStore` (matching how [`index.html`](../../../../poc/map/server/avalon/index.html) wires `window.AvalonPlanStore`, `window.AvalonPlanBinding`, and `window.AvalonPlan`) uncovered **3 cross-module defects** plus **1 Unicode revision-parity defect**. All 4 are now **fixed on `issue/817-m6`** and verified by passing regression tests in [`test_m6_epic1_integration.mjs`](../../../../poc/map/server/avalon/test_m6_epic1_integration.mjs) (10/10 pass, 0 todo) and [`test_plan_entry_browser.mjs`](../../../../poc/map/server/avalon/test_plan_entry_browser.mjs) (3/3 pass):

1. **Defect #1 (FIXED · HIGH · ADR 0001 / ADR 0002): `currentNowUtc` drift in `plan_binding.mjs`.**
   - *Fix:* [`plan_binding.mjs`](../../../../poc/map/server/avalon/plan_binding.mjs) now preserves `decision_cutoff.as_of_utc` in `toRawPlanInput()`, syncs `currentNowUtc` from pre-existing store state on init, and syncs `currentNowUtc` from `plan.decision_cutoff.as_of_utc` on external store updates (`planStore.subscribe`).
   - *Verified:* `destination change after expired #825 plan keeps expired status and as_of_utc` confirms reassigning a site keeps `evidence_state.status === "expired"`, `as_of_utc === "2026-12-31T00:00:00Z"`, and `snapshot_expired`.

2. **Defect #2 (FIXED · HIGH · ADR 0001 / ADR 0002): receipt audit loss across shared `ObservingPlanStore`.**
   - *Fix:* [`observing_plan.mjs`](../../../../poc/map/server/avalon/observing_plan.mjs) now retains the validated `receipts` array in `createObservingPlanStore` (exposed via cloned `currentReceipts()`), preserving it when `options.receipts` is omitted for the same `event` + `decision_cutoff.cutoff_utc` scope and clearing it whenever `receipts: null` is passed explicitly or the scope changes. [`plan_binding.mjs`](../../../../poc/map/server/avalon/plan_binding.mjs) syncs `currentReceipts` from `planStore.currentReceipts()` on init and external store updates.
   - *Verified:* `destination change after late-receipt #825 plan keeps unavailable status and receipt audit` confirms reassigning a site keeps `evidence_state.status === "unavailable"`, `no_eligible_receipts`, and `receipt_after_cutoff`, and an explicit target update with `receipts: null` clears `store.currentReceipts()`.

3. **Defect #3 (FIXED · MEDIUM · cross-UI state coupling): `plan_entry.mjs` reset bound `origin_ref` and `constraints` on target change.**
   - *Fix:* [`plan_entry.mjs`](../../../../poc/map/server/avalon/plan_entry.mjs) now accepts optional `observer` and `constraints` in `buildRawPlanFromEntry()`, passes active redacted `observer` and `constraints` from `store.current()` in `createPlanController.applySelection()`, clears a preserved `return_deadline_utc` only when it precedes the new target's `cutoff_utc`, and tracks `originDirty` in `mountPlanEntry()` so untouched modal target switches preserve both public and `session-alias` origins.
   - *Verified:* `target change via #825 preserves bound session origin and constraints without leaking coordinates` confirms `origin_ref` (`session-alias`), `constraints.setup_minutes: 45`, stale-deadline clearing, and zero coordinate leakage in serialized JSON.

4. **Defect #4 (FIXED · HIGH · cross-language parity): Unicode escaping mismatch in `canonicalJson`.**
   - *Discovered while fixing Defect #3:* Once `plan_entry.mjs` preserved `plan_binding.mjs`'s default `"St. John’s"` (U+2019) origin label in the browser test, JS `JSON.stringify` emitted literal UTF-8 `’` while Python `json.dumps(..., ensure_ascii=True)` emitted `\u2019`, producing different SHA-256 plan revisions (`revision_mismatch`).
   - *Fix:* Updated `canonicalJson()` in [`observing_plan.mjs`](../../../../poc/map/server/avalon/observing_plan.mjs) to escape `[\u007f-\uffff]` as lowercase `\uxxxx`, matching Python `json.dumps(..., ensure_ascii=True)` byte-for-byte.
   - *Verified:* Exact parity checked on ASCII, U+2019 (`St. John’s`), U+00E9 (`café`), U+007F (DEL), and non-BMP surrogate pairs; `test_plan_entry_browser.mjs` passes at both `1366px` and `320px`.

### Additional non-defect limitations and decisions

- **Related decisions:** [ADR 0001](../../../decisions/0001-forecast-availability.md) (separate release/receipt/valid/cutoff times, UTC joins, `America/St_Johns` display), [ADR 0002](../../../decisions/0002-provider-fidelity.md) (provider provenance, explicit unknown/unavailable states, no silent fallback, no uncalibrated probability claims), [PRD 0001](../../../prd/0001-observing-trip.md), [RFC 0001](../../../rfc/0001-replay.md).
- **No live provider collection or field calibration:** All M6.1 checks run offline on retained local records, computed Horizons references, and synthetic fixtures. Downstream M6 epics wire live WeatherNext 3 / HRDPS / Horizons fetches, routing, and full Map/Compare/Trip re-execution against the shared plan revision.
- **Double `avalon:planchange` notification:** When `plan_entry.mjs` updates the shared store, both `plan_entry.mjs` and `plan_binding.mjs` (via `planStore.subscribe`) emit `avalon:planchange` with the same new `revision`. Harmless today, worth deduplicating when downstream views attach expensive re-computations.
- **Browser storage & environment note:** `v4_replay` and `/avalon/trip-v4` require the offline `uv` command (the sibling M4 venv lacks `numpy`); `observing_plan.py` and `/avalon/observing-plan/validate` use Python stdlib + FastAPI only.

## Reproduction commands

Run from the repository root (or `/Users/tusharsariya/Projects/advancedWeather-817-m6`):

```sh
# 1. Combined M6.1 Node + browser suites (36/36 passing, 0 todo)
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_m6_epic1_integration.mjs \
  poc/map/server/avalon/test_observing_plan.mjs \
  poc/map/server/avalon/test_plan_entry.mjs \
  poc/map/server/avalon/test_plan_entry_browser.mjs \
  poc/map/server/avalon/test_plan_binding.mjs

# 2. Existing M6.1 Python contract & route suite
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest poc.map.server.avalon.test_observing_plan -v

# 3. Pinned M5 replay baseline verifier (offline uv)
PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.avalon.v4_replay --require-retained
```
