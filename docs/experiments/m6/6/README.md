# M6.6 · Combined integration verification (Epic #823)

December 23, 2026 · [Epic #823](https://github.com/TusharSariya/advancedWeather/issues/823) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `aa125cf07648b5f61119c6cb978734673b01e8dc` (`origin/master`).
Cost: **$0 spend**, offline/local execution only, **0 external network requests**, **0 provider bytes**.

## Summary

All three merged M6.6 modules (`event_timeline_bridge.mjs` [#843](https://github.com/TusharSariya/advancedWeather/issues/843), `trip_decision_view.mjs` [#847](https://github.com/TusharSariya/advancedWeather/issues/847), and `plan_persistence.mjs` [#848](https://github.com/TusharSariya/advancedWeather/issues/848)) were exercised together alongside `site_alternatives.mjs` ([#841](https://github.com/TusharSariya/advancedWeather/issues/841)) inside the live local Avalon app over loopback HTTP endpoints (`POST /avalon/sites/shortlist`, `POST /avalon/routes/round-trip`, `POST /avalon/weather/check-schedule`, `POST /avalon/v4/live-decision`, `POST /avalon/v4/recompute`, and pinned M5 `POST /avalon/trip-v4`) across desktop (`1366×826`) and mobile (`320×680`) viewports.

From **one shared observing plan** (`avalon-observing-plan/v1`, `st-johns` → `whitbourne`), Design A presents an actionable itinerary **with the Trip drawer CLOSED** when evidence supports driving, or explains precisely what prevents a recommendation when access is unknown or sources are expired. Repeating the full pipeline past expiry (`as_of_utc: 2027-02-15T00:00:00Z` and clock-driven `pageshow` expiry) suppresses every away recommendation (`eligible: []`, `graph_status: "expired"`, `overlayVisible: false`, `recommended_site_id: null`, `has_drive_line: false`, **0** road `<polyline>` elements, `action: "cleared"`) — **no stale recommendation survives**.

Provider/retained evidence and simulations remain strictly separated per [ADR 0001](../../../decisions/0001-forecast-availability.md) and [ADR 0002](../../../decisions/0002-provider-fidelity.md). All outputs enforce `probability_claim_status: "uncalibrated-withheld"` and `silent_fallback_permitted: false`.

## Integrated modules (all merged on `origin/master`)

| Package | Issue | Module / Surface | Role in M6.6 | Report |
|---|---|---|---|---|
| M6.4.4 | [#841](https://github.com/TusharSariya/advancedWeather/issues/841) | [`site_alternatives.mjs`](../../../../poc/map/server/avalon/site_alternatives.mjs) · Design A overlay | Bounded pins, local OSRM road polyline (zero straight-line substitute), viewing cones, ETA callout | [`m6/4/4/README.md`](../4/4/README.md) |
| M6.6.1 | [#843](https://github.com/TusharSariya/advancedWeather/issues/843) | [`event_timeline_bridge.mjs`](../../../../poc/map/server/avalon/event_timeline_bridge.mjs) · Single `.clock` timeline | Setup/event bounds, `America/St_Johns` + valid-time readout, cloud legend (`0%` vs `Missing / masked`), overlays, distant-event gap check | [`m6/6/1/README.md`](1/README.md) |
| M6.6.2 | [#847](https://github.com/TusharSariya/advancedWeather/issues/847) | [`trip_decision_view.mjs`](../../../../poc/map/server/avalon/trip_decision_view.mjs) · `POST /avalon/v4/live-decision` | Trip decision panel (`#trip-decision-slot`) + Design A compact map explainer (`#trip-map-explainer`), equal prominence, expiry clearing | [`m6/6/2/README.md`](2/README.md) |
| M6.6.3 | [#848](https://github.com/TusharSariya/advancedWeather/issues/848) | [`plan_persistence.mjs`](../../../../poc/map/server/avalon/plan_persistence.mjs) · `POST /avalon/v4/recompute` | Opt-in redacted local save, reload GPS discard, expired reopen gate, immutable `D0 -> D1` recompute diff, complete deletion | [`m6/6/3/README.md`](3/README.md) |

Combined integration test suite: [`poc/map/server/avalon/test_m6_epic6_integration.mjs`](../../../../poc/map/server/avalon/test_m6_epic6_integration.mjs).

## Inputs and evidence separation

| Input | `evidence_kind` / `mode` | Provenance | Dates (UTC / `America/St_Johns`) |
|---|---|---|---|
| Shared observing plan (`epic6-shared-whitbourne-plan`) | `simulation` | Synthetic plan joining `st-johns` → `whitbourne` across `#841`/`#843`/`#847`/`#848` | Cutoff `2026-12-23T21:00:00Z` (`17:30 NST`), depart `21:25Z` (`17:55 NST`), window `22:00Z–23:00Z` (`18:30–19:30 NST`), deadline `2026-12-24T01:00:00Z` (`21:30 NST`) |
| Simulated local road graph (`avalon-osrm-graph/v1`) | `simulation` | Synthetic public corridor polyline (`5` points for `whitbourne`, intentionally absent for `unmapped-park`) | Valid through `2027-01-31T00:00:00Z` (expired replay sets `2026-12-24T00:00:00Z`) |
| Same-time cloud comparison (`comparePinsAtInstant` → `buildGroundedComparison`) | `retained` label (synthetic cell fixture) | Exact UTC match at `2026-12-23T22:00:00Z`: `Whitbourne 82.8% vs St. John’s 99.0% (−16.2 pp total cloud) · HRDPS total cloud` | Valid `2026-12-23T22:00:00Z` (`18:30 GMT-3:30`) |
| Distant solar eclipse (`distant-solar-eclipse-2027-08-02`) | `simulation` (`geometry-only`) | `BRIDGE_EVENT_FIXTURES` queried against live `POST /avalon/weather/check-schedule` | Start `2027-08-02T09:00:00Z`; next useful check `2027-07-18T09:00:00Z` |
| Expired aurora (`aurora-ovation-expired-sim`) | `retained` (expired) | `BRIDGE_EVENT_FIXTURES` evaluated at `as_of_utc: 2027-02-15T00:00:00Z` | `overlayVisible: false`, `expired: true` |
| Parked-stop recompute (`D0 -> D1`) | `simulation` | Synthetic `parked_stop` legal turnout fed to live `POST /avalon/v4/recompute` | `D0` cutoff `2027-01-11T00:00:00Z`, `D1` cutoff `2027-01-11T01:15:00Z`, added snapshot `snap-upd-2110` |
| Mock session GPS fix | Synthetic (never persisted) | In-memory browser geolocation mock (`-52.73419, 47.58127`) | Session-only; discarded on reload and blocked/redacted on opt-in save |
| Pinned M5 `#739` replay (`POST /avalon/trip-v4`) | `retained` WN3 (`status: "available"`) + synthetic opening benchmark | Live local `POST /avalon/trip-v4` using `uv run --offline` with `numpy`/codec deps (see [`m5/v4/replay/README.md`](../../m5/v4/replay/README.md)) | Unchanged `#739` contract |

No raw provider payloads, API keys, private coordinates, personal routes, or uncalibrated trip-success probability claims are stored or rendered.

## End-to-end integrated trace

From `/opt/homebrew/bin/node --test poc/map/server/avalon/test_m6_epic6_integration.mjs`:

```json
{
  "m6_epic6_pipeline": "PASS",
  "shared_plan_id": "epic6-shared-whitbourne-plan",
  "whitbourne_outbound_s": 1800,
  "whitbourne_geometry_points": 5,
  "unmapped_straight_line_fallback": false,
  "cloud_diff_summary": "Whitbourne 82.8% vs St. John’s 99.0% (−16.2 pp total cloud) · HRDPS total cloud",
  "distant_next_check_utc": "2027-07-18T09:00:00Z",
  "live_decision_action": "drive",
  "unknown_access_action": "abstain",
  "recompute_prior_preserved": true,
  "recompute_added_snapshots": ["snap-upd-2110"],
  "expired_eligible_count": 0,
  "expired_graph_status": "expired",
  "expired_aurora_visible": false,
  "m5_739_retained_status": "available",
  "m5_739_unknown_utility": [-1.08, 0.92],
  "m5_739_bounded_utility": [0.12, 0.52],
  "m5_739_mass_at_tie": 0.54,
  "m5_739_sampling_allowance": 0.1324
}
```

Live browser Design A callout and synchronized clock readout (`1366×826`, Trip drawer CLOSED):

- Callout (`#site-alternatives-callout`): `Whitbourne (Sim) · 89.0 km · 30 min one-way · ETA Dec 23, 18:25 GMT-3:30`
- Clock readout (`#event-time-readout`): `Selected: Dec 23, 2026, 18:30:00 GMT-3:30 (2026-12-23T22:00:00Z)Weather valid: Dec 23, 2026, 18:30:00 GMT-3:30 (2026-12-23T22:00:00Z)`
- Explainer overlaps at `1366×826`: `[]`
- `#captures` present on clean offline server (no `/timeline` forecast store attached): `false` (see Unresolved risks below)

## Design A acceptance matrix (Trip drawer CLOSED)

| Check | Desktop (`1366×826`) | Mobile (`320×680`) | Evidence |
|---|---|---|---|
| Origin & destination legible | PASS | PASS | `St. John’s` / `Whitbourne` in pins, `#site-alternatives-callout`, and `#trip-map-explainer` |
| Highlighted road route (zero straight-line substitute) | PASS | PASS | `polyline[data-role="osrm-route-line"][data-straight-line="false"]` for `whitbourne`; **0** polylines for `unmapped-park` |
| Travel time & arrival (`America/St_Johns`) | PASS | PASS | `89.0 km · 30 min one-way · ETA Dec 23, 18:25 GMT-3:30` |
| Selected local time (single `.clock` bar, immutable `plan.interval`) | PASS | PASS | `document.querySelectorAll(".clock").length === 1`; `rangeInputs <= 1`; `plan.interval` unchanged |
| Alternatives & distinct V4 choice vs inspecting site | PASS | PASS | `>= 3` `.alt-pin` markers; `V4 choice: Whitbourne` vs `Inspecting: West Turnout` |
| Grounded same-time diff vs home & non-probability notice | PASS | PASS | `82.8% vs 99.0% (−16.2 pp total cloud) · HRDPS total cloud`; `not a success probability` |
| Cloud legend (`0% (clear)` vs `Missing / masked`) | PASS | PASS | `#event-cloud-legend` contains both swatches |
| Source age / capture readout (`#captures`) | GAP (no live `/timeline` store) | GAP (no live `/timeline` store) | `captures_present: false` when clean offline server has no forecast store; see Risk #2 |
| `#trip-map-explainer` non-overlap with map controls | PASS (`[]`) | **FINDING** (`.alt-dock`) | Exact `320px` overlap logged below for `#850` CSS polish |
| Opt-in redacted save, reload GPS discard, expired reopen gate, live `D0 -> D1` recompute, delete | PASS | PASS | `avalon.m6.savedPlans.v1` redacts GPS, raw `lat`/`lon` throws with 0 writes, reload discards GPS, expired gate hides CTA/itinerary, `D0 -> D1` preserves `D0` + shows `snap-upd-2110`, delete empties `localStorage` |
| Expired source replay across `#841`/`#843`/`#847`/`#848` | PASS | PASS | `eligible: []`, `graph_status: "expired"`, `overlayVisible: false`, `recommended_site_id: null`, **0** polylines, `action: "cleared"`, `Next check:` in `NST`/`NDT` |
| `#trip-v4-slot` preserved as `article.firstElementChild` | PASS | PASS | Verified on Trip view open |
| Privacy & network hygiene | PASS | PASS | 0 external requests, 0 page errors, 0 secret coordinate leaks, 0 uncalibrated probability text |

## Comparison vs. pinned M5 `#739` replay (`POST /avalon/trip-v4`)

| Aspect | Pinned M5 `#739` replay (`/avalon/trip-v4`) | M6.6 integrated Avalon app (`#841`/`#843`/`#847`/`#848`) |
|---|---|---|
| Shared observing plan | Fixed two-town opening benchmark + retained WN3 count (`status: "available"`, `[-1.08, 0.92]` unknown, `[0.12, 0.52]` bounded, tie `0.54`, sampling allowance `0.1324`) | One shared `avalon-observing-plan/v1` drives shortlist, routing, timeline, live decision, Design A map card, and persistence |
| Trip drawer closed | Hidden inside Trip drawer | Map shows origin, destination, OSRM route, travel time, ETA, selected local time, alternatives, grounded cloud diff, and legend |
| Unknown access & unavailable geometry | Static flags inside replay | `abstain` hides departure CTA/itinerary and explains missing access; unmapped site draws **0** straight-line polylines |
| Distant events | Not supported on map timeline | `geometry-only` mode with zero clamping and live `POST /avalon/weather/check-schedule` (`2027-07-18T09:00:00Z`) |
| Persistence & recheck | Ephemeral; no opt-in saved plans | Redacted opt-in local save, reload GPS discard, expired reopen gate, immutable `D0 -> D1` recompute diff, complete deletion |
| Expired source survival | Refuses expired WN3 pin before querying | Suppresses every away candidate (`eligible: []`), expires graph, hides aurora, clears map advice, and withholds reopened plan advice |
| M5 replay isolation | Canonical baseline | Unmodified; `#trip-v4-slot` remains `article.firstElementChild` |

## Verification results

All checks ran locally offline at **$0 spend** against `origin/master@aa125cf07648b5f61119c6cb978734673b01e8dc`:

| Command / Suite | Result |
|---|---|
| `test_m6_epic6_integration.mjs` (live pipeline + M5 `#739` replay + Design A Playwright `1366px` & `320px`) | **4 / 4 passed** (20.3 s) |
| `test_event_timeline_bridge.mjs` (#843) | **6 / 6 passed** |
| `test_trip_decision_view.mjs` (#847) | **5 / 5 passed** |
| `test_plan_persistence.mjs` (#848) | **6 / 6 passed** |
| `test_site_alternatives.mjs` (#841) | **7 / 7 passed** |
| **Total combined Node run** | **28 / 28 passed, 0 failed, 0 skipped** (21.3 s) |

*(Note: `test_m6_epic6_integration.mjs` boots the local FastAPI server via `uv run --offline --with fastapi --with httpx --with numpy --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c` so `POST /avalon/trip-v4` executes the real retained WN3 replay instead of failing with `ModuleNotFoundError: No module named 'numpy'` in the lighter M4 `.venv`. Pass `AVALON_TEST_PYTHON` only to override.)*

## Unresolved risks, cross-module findings, and decisions (ADR 0002)

1. **`320px` cross-module overlap between `#trip-map-explainer` (#847) and `.alt-dock` (#841) — handoff to `#850`:**
   When a routing dataset is loaded into `AvalonSiteAlternatives`, `.alt-dock` expands to `118px` wide (`left: 194, right: 312, top: 329, bottom: 373`). At `320×680`, `#trip-map-explainer` (`left: 8, right: 206, top: 293, bottom: 373`, CSS `right: 114px`) overlaps `.alt-dock` by **12 px horizontally × 44 px vertically**. Earlier single-module `test_trip_decision_view_browser.mjs` did not load a routing dataset into `.alt-dock`, so this only surfaced in combined epic verification. Left untouched per `#823` test-only scope for `#850` CSS polish (alongside `#843`/`#848`'s existing note on `#plan-entry-views-chip` `5px` overflow in Trip view at `320px`).
2. **Source-age readout when no `/timeline` forecast store is loaded:**
   With no retained HRDPS/WN3 forecast store served by `/timeline` on the clean offline server, `#captures` does not render (`captures_present: false`). `#trip-map-explainer` still displays expiry state and `Next check:` when cleared/expired, and `#event-time-readout` displays UTC + `America/St_Johns` alignment. Ensure release testing (`#849`) verifies source-age/capture visibility with a checkpointed forecast store attached.
3. **Runtime dependency split for `POST /avalon/trip-v4`:**
   The lighter M4 `.venv` lacks `numpy`, causing `POST /avalon/trip-v4` to return HTTP `500` when a retained WN3 store is present on disk (`ModuleNotFoundError: No module named 'numpy'` in `m4/wn3/expanded.py`). Running via `uv run --offline --with ...` resolves this cleanly and returns `200` with `Cache-Control: no-store` and `retained.status: "available"`.
4. **No default request builders auto-fired on page load:**
   Per ADR 0002 zero-silent-fallback hygiene, `AvalonTripDecision` and `AvalonPlanPersistence` stay `idle` on page load until a caller supplies explicit request inputs or registers a request builder.
5. **Simulated vs. field evidence & probability claims:**
   This epic verification exercises synthetic observing plans, road edges, and `parked_stop` recomputes alongside the retained M5 `#739` WN3 count. No live field observations, real nighttime access permissions, or calibrated trip-success probabilities are claimed (`probability_claim_status: "uncalibrated-withheld"`). Field calibration remains optional research.
6. **Related decisions & specs:** [ADR 0001](../../../decisions/0001-forecast-availability.md), [ADR 0002](../../../decisions/0002-provider-fidelity.md), [PRD 0001](../../../prd/0001-observing-trip.md), [RFC 0001](../../../rfc/0001-replay.md).

## Reproduction commands

Run from the repository root:

```sh
# Combined M6.6 epic integration test (live HTTP pipeline + M5 #739 replay + Playwright 1366px/320px)
# plus all three M6.6 child unit suites and #841 unit suite
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_m6_epic6_integration.mjs \
  poc/map/server/avalon/test_event_timeline_bridge.mjs \
  poc/map/server/avalon/test_trip_decision_view.mjs \
  poc/map/server/avalon/test_plan_persistence.mjs \
  poc/map/server/avalon/test_site_alternatives.mjs

# Whitespace check against origin/master
git diff --check origin/master..HEAD
```
