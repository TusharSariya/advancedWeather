# M6.1.3 · Bind GPS, map clicks and trip preferences

December 23, 2026 · [Issue #826](https://github.com/TusharSariya/advancedWeather/issues/826) · [Parent #817](https://github.com/TusharSariya/advancedWeather/issues/817) · [Upstream M6.1.1 (#822)](https://github.com/TusharSariya/advancedWeather/issues/822) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `8414b3aa40731499f852c19f50dca98ae1ba9e5f` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.1.3 adds [`plan_binding.mjs`](../../../../../poc/map/server/avalon/plan_binding.mjs) and [`plan_binding.css`](../../../../../poc/map/server/avalon/plan_binding.css) to bind browser GPS status, explicit map selections, and trip preferences into the shared `avalon-observing-plan/v1` store (`createObservingPlanStore`). Origin and observing site stay strictly separate, GPS denials/timeouts/unavailable states remain explicit while permitting manual pin or public town fallback, changing the destination preserves the origin and immediately clears stale scores across `map`, `compare`, and `trip`, and exact GPS/custom coordinates remain strictly in in-memory session state.

## Inputs and dated references

| Input | Kind | Dates / Window (UTC) | Role in M6.1.3 |
|---|---|---|---|
| St. John's & Whitbourne anchors (`st-johns`, `whitbourne`) | Public synthetic town anchors (`PUBLIC_SITE_PRESETS`) | `2026-12-23T21:00:00Z` to `2026-12-23T23:00:00Z` | Default replay anchor for negative checks (explicit `unavailable` evidence, no silent fallback, late receipts, expiry) |
| Synthetic retained metadata test input | Offline synthetic contract fixture (mirrors M6.1.1) | Release `2026-12-23T02:00:00Z`; receipt `2026-12-23T03:36:28.113539Z`; expires `2026-12-30T03:22:10Z` | Positive invalidation checks confirming bound decisions clear across `map`, `compare`, and `trip` on origin/site/preference/mode updates |
| Synthetic session GPS & manual map pins | In-memory synthetic test coordinates only (not committed as plan data) | Fix `2026-12-23T20:59:30Z` | Privacy checks verifying zero coordinate leakage into serialized `avalon-observing-plan/v1` JSON, DOM output, events, or browser storage |
| Return deadline & DST test vectors | Synthetic RFC 3339 / `America/St_Johns` wall-time fixtures | Valid `2026-12-24T01:00:00-03:30` (`2026-12-24T04:30:00Z`); fall-back `2026-11-01T01:30:00`; spring-forward `2026-03-08T02:30:00`; wrong offset `-03:00`; before cutoff `2026-12-23T19:00:00Z` | Strict ADR 0001 timezone parsing and fail-closed rejection |

No raw provider payloads, API keys, private coordinates, or personal routes are persisted or committed.

## Binding contract and changed modules

- **Controller & UI module:** [`plan_binding.mjs`](../../../../../poc/map/server/avalon/plan_binding.mjs)
  - `createPlanBindingController`: wraps `createObservingPlanStore()` from [`observing_plan.mjs`](../../../../../poc/map/server/avalon/observing_plan.mjs) and stores exact GPS/custom coordinates in a private in-memory closure only (`sessionCoords`), exposing opaque session IDs (`session-origin-<n>`, `session-site-<n>`) with `private_coordinates_redacted: true` to the shared plan.
  - Explicit role actions: `assignOrigin(selection)`, `assignObservingSite(selection)` (aliased `assignDestination`), `clearOrigin()`, `clearObservingSite()`. Assigning or clearing one role never overwrites the other.
  - Strict preset bijection: `toPlanSiteId` / `fromPlanSiteId` map `stjohns` ↔ `st-johns` and `whitbourne` ↔ `whitbourne`; unknown IDs fail closed without silent fallback.
  - GPS status tracking: `recordGpsStatus` accepts `idle`, `locating`, `ready`, `denied`, `timeout`, `unavailable`, `stale`, `invalid`, `canceled`, `insecure`. Failure states never invent or simulate GPS fixes and permit explicit manual map pin or public town selection while keeping the failure state visible.
  - Trip preferences & mode binding: `updatePreferences` validates `setup_minutes`, `pack_up_minutes`, `cooldown_minutes`, `max_outbound_drive_seconds`, `preferred_round_trip_drive_hours`, `return_deadline` (strict RFC 3339 / `America/St_Johns` DST validation), `darkness_preference` (`astronomical`, `nautical`, `civil`, `any`), `min_horizon_clearance_deg`, `method` (`visual`, `camera`, `telescope`), `timing_mode` (`continuous`, `scheduled`), `minimum_continuous_seconds`, `scheduled_exposure_seconds`, `band`, and `path_models`. Invalid updates throw `PlanValidationError` and leave the previous plan revision and bound scores untouched.
  - V4 settings bridge: `applyV4Settings` and `exportV4Settings` bridge losslessly with [`v4_settings.mjs`](../../../../../poc/map/server/avalon/v4_settings.mjs) via `validateV4Settings` and `toV4Settings` while preserving non-V4 fields (`method`, `setup_minutes`, `return_deadline_utc`, `darkness_preference`, `origin_ref`, `map_pin_ref`).
  - Cross-view invalidation: every committed change produces a new canonical SHA-256 `revision`, clears all bound view scores inside `ObservingPlanStore`, marks `map`, `compare`, and `trip` as `invalidated` with `changed_fields`, and dispatches `avalon:planchange`.
  - ADR 0002 safeguards: `defaultObservingPlanInput` starts with `evidence_kind: "unknown"`, `evidence_state.status: "unavailable"`, `silent_fallback_permitted: false`, and `probability_claim_status: "uncalibrated-withheld"`. `recordViewScore` rejects binding against unavailable/stale/expired evidence, rejects stale revisions, and rejects `"calibrated"` probability claims.
- **Stylesheet:** [`plan_binding.css`](../../../../../poc/map/server/avalon/plan_binding.css)
- **Additive hooks:**
  - [`device_location.js`](../../../../../poc/map/server/avalon/device_location.js): dispatches `avalon:locationstatus` with `{state, reason, timestampUtc}` (and `accuracyM` / `fixTimeUtc` only when `state === 'ready'`). Never includes latitude, longitude, or raw coordinates.
  - [`routes.py`](../../../../../poc/map/server/avalon/routes.py): serves `/plan_binding.css` and `/plan_binding.mjs` behind the existing loopback `guard`.
  - [`index.html`](../../../../../poc/map/server/avalon/index.html): links `/plan_binding.css`, inserts `<div id="plan-binding-slot"></div>` inside Trip view (preserving `#trip-v4-slot` as `article.firstElementChild`), creates `window.AvalonPlanStore` and `window.AvalonPlanBinding`, mounts `mountPlanBinding` in Trip, and displays `.plan-invalidation-banner` in Map/Compare when `avalon:planchange` clears prior scores.
- **Tests:** [`test_plan_binding.mjs`](../../../../../poc/map/server/avalon/test_plan_binding.mjs)

## Privacy guarantees

1. Exact GPS fixes and custom map-click coordinates reside solely inside the private `sessionCoords` closure of `createPlanBindingController` (in-memory session state only).
2. `assertNoRawCoordinates` rejects forbidden coordinate keys (`lat`, `lon`, `lng`, `latitude`, `longitude`, `coordinates`, `coord`, `coords`, `gps`) anywhere in raw plan inputs, preference patches, committed plans, session summaries, or emitted events.
3. `assertNoCoordinateLeak` confirms exact/rounded coordinate substrings from `sessionCoords` never appear in serialized `avalon-observing-plan/v1` JSON or DOM dumps.
4. `plan_binding.mjs` performs zero writes to `localStorage`, `sessionStorage`, cookies, URL query/hash strings, or console logs.
5. `device_location.js` emits status events (`avalon:locationstatus`) without latitude/longitude fields.

## Comparison vs. pinned M5 replay

Reference baseline: [`docs/experiments/m5/v4/replay/README.md`](../../../m5/v4/replay/README.md) (`#739`).

| Aspect | Pinned M5 replay (`#739`) | M6.1.3 Plan Binding (`#826`) |
|---|---|---|
| Origin vs. destination | Separate local widget state; `v4_trip.mjs` explicitly ignores map pin, scrubber, and Trip origin | Explicit "Use selected point as origin" and "Use selected point as observing site" actions backed by `avalon-observing-plan/v1`; changing destination preserves origin |
| GPS denial / timeout / unavailable | UI status text inside `device_location.js` only; no structured event | Structured `avalon:locationstatus` event consumed by `plan_binding.mjs`; explicit failure status preserved while allowing manual map pin or public preset fallback |
| Score invalidation across Map, Compare, Trip | No shared revision token clearing prior view scores | Every origin, site, preference, mode, or timing change bumps canonical SHA-256 `revision`, clears bound view decisions, and updates Map/Compare/Trip freshness states |
| Trip constraints & observing mode | `v4_settings.mjs` covers timing, drive caps, prices, hurdle, path models (no `method`, `setup_minutes`, `return_deadline`, or `darkness_preference`) | Captures full `observing_mode` (`visual`/`camera`/`telescope`, `continuous`/`scheduled`) and `constraints` (setup, drive caps, strict RFC 3339 / `America/St_Johns` return deadline, darkness preference) with lossless `v4_settings.mjs` bridge |
| Privacy & coordinate handling | Coordinates stay in `AvalonSelection` / `tripPoints` memory | Enforced by `assertNoRawCoordinates` + `assertNoCoordinateLeak`; only redacted session aliases enter `avalon-observing-plan/v1` JSON and `POST /avalon/observing-plan/validate` |
| Unchanged M5 compatibility | Existing `#trip-v4-slot`, `/avalon/trip-v4`, and M5 replay behavior intact | `#trip-v4-slot` remains `article.firstElementChild` in Trip view; existing `v4_settings.mjs`, `point_selection.mjs`, `observing_plan.mjs`, and `routes.py` tests remain green |

## Verification results

All checks ran locally with zero network access and $0 spend:

| Command / Suite | Result |
|---|---|
| `test_plan_binding.mjs`, `test_observing_plan.mjs`, `test_v4_settings.mjs`, `test_point_selection.mjs`, `test_trip_options.mjs` (Node `/opt/homebrew/bin/node`) | **29 passed, 0 failed, 1 skipped** (opt-in `DIRECTION_REPLAY=1`) |
| `test_observing_plan`, `test_point_inspector_routes`, `test_display`, `test_timeline_ui` (Python 3.14 venv) | **16 / 16 passed** (0.136 s) |
| Cross-language route check inside `test_plan_binding.mjs` (`TestClient`: `GET /avalon`, `GET /plan_binding.mjs`, `GET /plan_binding.css`, `POST /avalon/observing-plan/validate`) | **Passed**, byte-for-byte SHA-256 `revision` parity and zero coordinate leakage |

Note: headless Playwright browser tests (`test_v4_trip_browser.mjs`, `test_startup_browser.mjs`) were not executed in this worktree because `poc/map/web/node_modules/playwright-core` is not installed offline. DOM mount and event-handling behavior for `mountPlanBinding` are verified via a deterministic fake-DOM regression test in `test_plan_binding.mjs`.

## Acceptance check mapping

- **Denied GPS permits a manual pin; changing destination preserves origin and clears old scores:** Verified in `test_plan_binding.mjs` (controller tests + `mountPlanBinding` DOM test + `device_location.js` event check).
- **Missing or stale input explicitly marked unavailable; prevent silent fixture fallback:** Verified (`defaultObservingPlanInput` starts `unavailable` with `silent_fallback_permitted: false`, rejects score binding while unavailable, excludes `receipt_after_cutoff`, marks expired snapshots `expired`).
- **Automated regression checks; distinguish provider output from simulations; no uncalibrated probability claims:** Verified (`evidence_kind` preserved distinctly, `"calibrated"` rejected with `uncalibrated_probability_forbidden`, `probability_claim_status` defaults to `"uncalibrated-withheld"`).

## Limitations and handoff notes for M6.4.1 (#836)

- **Limitations:** No live provider collection, no field calibration, and no calibrated trip-success percentages. Pinned M5 replay (`#trip-v4-slot`) remains explicitly separate from the session plan controller until downstream replay integration wires them together. Full Playwright visual verification was skipped because `playwright-core` is absent in the offline worktree.
- **Handoff to M6.4.1 (#836):**
  - Read the active plan and revision from `window.AvalonPlanBinding` / `window.AvalonPlanStore` (do not read raw coordinates into shared requests or persisted state).
  - Bind rendered view decisions via `controller.recordViewScore(view, {revision, decisionId, payload, probabilityClaimStatus})` and clear UI outputs whenever `controller.getViewScore(view)` returns `null` or `avalon:planchange` reports `invalidatedViews`.
  - When local routing needs exact coordinates for a session-only origin or site, retrieve them exclusively via `controller.getSessionCoordinates("origin" | "destination")` in memory for the local calculation only — never serialize or log them.
  - Pair with M6.1.2 (#825) by routing event/interval/cutoff updates through `controller.updateEventAndInterval(...)` or directly into the shared `window.AvalonPlanStore`.

## Reproduction commands

Run from `/Users/tusharsariya/Projects/advancedWeather-826-m6` (or repository root after merge):

```sh
# 1. JS unit, controller, DOM-mount, privacy, and route-parity tests
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_plan_binding.mjs \
  poc/map/server/avalon/test_observing_plan.mjs \
  poc/map/server/avalon/test_v4_settings.mjs \
  poc/map/server/avalon/test_point_selection.mjs \
  poc/map/server/avalon/test_trip_options.mjs

# 2. Python observing-plan and Avalon route regression tests
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest \
  poc.map.server.avalon.test_observing_plan \
  poc.map.server.avalon.test_point_inspector_routes \
  poc.map.server.avalon.test_display \
  poc.map.server.avalon.test_timeline_ui -v
```
