# M6.6.1 · Connect the event list to the map and timeline

December 23, 2026 · [Issue #843](https://github.com/TusharSariya/advancedWeather/issues/843) · [Parent #823](https://github.com/TusharSariya/advancedWeather/issues/823) · Upstream [#825](https://github.com/TusharSariya/advancedWeather/issues/825), [#827](https://github.com/TusharSariya/advancedWeather/issues/827), [#838](https://github.com/TusharSariya/advancedWeather/issues/838) · Downstream #847 (M6.6.2) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `43ac75abda5ab9ac102893f9b6fdbfa4ccb985de` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 external network requests**, **0 provider bytes**.

## Summary

M6.6.1 connects the observing event list (`plan_entry.mjs` / `event_index.py` / `weather_check_schedule.py`) to the Avalon map canvas and **one synchronized timeline** (**Design A · Explain the trip on the map**). It introduces no second time bar: setup/event bounds, `Arrival` / `Observe` / `End` jumps, side-by-side `America/St_Johns` and actual weather valid times, pin comparisons at the same UTC instant, and distant-event weather-gap banners all mount directly inside the existing `.clock` scrubber (`overlay/timeline.js`).

## Inputs and dated references

| Input | Kind | Dates / Window (UTC) | Role in M6.6.1 |
|---|---|---|---|
| St. John's & Whitbourne anchors (`st-johns`, `whitbourne`) | Public town anchors (`event_geometry.PUBLIC_SITES`) | `2026-12-23T20:00:00Z`–`2026-12-23T23:00:00Z` (cutoff `2026-12-23T21:00:00Z`) | In-range negative/positive replay comparison at one exact UTC instant |
| Distant solar eclipse example (`distant-solar-eclipse-2027-08-02`) | Synthetic distant geometry fixture (`simulation`) | `2027-08-02T09:00:00Z`–`2027-08-02T11:30:00Z` (arrival `08:15Z`, max `10:07Z`) | Proves distant event renders geometry only, zero clamping, zero fabricated weather, and next useful check `2027-07-18T09:00:00Z` (`2027-07-18 06:30:00-02:30 NDT`) via `/avalon/weather/check-schedule` |
| Total / annular / partial solar eclipse fixture (`solar-eclipse-total-sim`) | Synthetic `#709` contact fixture (`simulation`) | `2026-12-23T21:00:00Z`–`2026-12-23T23:00:00Z` | Path limits, centreline, time-dependent shadow indicator, site contact phases, and `partial` / `annular` / `total` distinction |
| Lunar eclipse fixture (`lunar-eclipse-sim`) | Synthetic `#709` phase fixture (`simulation`) | `2026-12-24T17:58:00Z`–`2026-12-24T18:06:00Z` | Local phase (`penumbral`) and horizon visibility (`below-horizon`) indicator |
| Expired NOAA OVATION aurora (`aurora-ovation-expired-sim`) | Retained/expired test record (`retained`) | Valid `2026-12-22T16:25:00Z`–`2026-12-22T16:55:00Z`, expired `16:55Z` | Proves expired activity is hidden (`overlayVisible: false`, 0 canvas draw calls) with explicit recheck time `2026-12-23T21:30:00Z` |
| Jupiter, meteor radiant, comet, occultation fixtures | Synthetic `#711` / `#712` fixtures (`simulation`) | `2027-01-10T00:00:00Z`–`2027-01-10T05:00:00Z` | Bearing vectors & altitude readouts, radiant direction starburst, and time-resolved occultation track |
| Local event index (`GET /avalon/events/query`) | Bundled Horizons + synthetic M5 fixtures | `2026-12-22T00:00:00Z`–`2027-01-12T00:00:00Z` | Queried only when explicitly opened/requested by user (0 unrequested calls on page load) |

No raw provider payloads, private coordinates, personal routes, API keys, or uncalibrated trip-success probabilities are stored or rendered.

## Design A timeline and overlay contract

### Changed files

- [`event_timeline_bridge.mjs`](../../../../../poc/map/server/avalon/event_timeline_bridge.mjs): Pure helpers (`computeTimelineBounds`, `evaluateWeatherCoverageGap`, `formatSideBySideTimes`, `computeTimelinePercent`, `classifyCloudCell`, `buildCloudLegendDescriptor`, `comparePinsAtInstant`, `buildSolarEclipseOverlay`, `buildLunarEclipseOverlay`, `buildAuroraOverlay`, `buildBearingOverlay`, `buildTrackOverlay`, `buildEventOverlay`), headless `createEventTimelineController`, canvas painter `paintEventTimelineOverlay`, and `mountEventTimelineBridge`.
- [`event_timeline_bridge.css`](../../../../../poc/map/server/avalon/event_timeline_bridge.css): Responsive desktop (`1366px`) and mobile (`320px`) styling with focus-mode and hidden-timeline handling.
- [`routes.py`](../../../../../poc/map/server/avalon/routes.py): Additive `GET /event_timeline_bridge.mjs` and `GET /event_timeline_bridge.css` asset routes under `guard(request)` and existing CSP/`no-store`/`nosniff` headers (`+2` lines).
- [`index.html`](../../../../../poc/map/server/avalon/index.html): Minimal additive stylesheet link, weather/event canvas hooks inside `paint()`, `onWeatherHourChange` hook inside `setTime()`, and `mountEventTimelineBridge` mount exposing `window.AvalonEventBridge` (`+16/-3` lines).
- Tests:
  - [`test_event_timeline_bridge.mjs`](../../../../../poc/map/server/avalon/test_event_timeline_bridge.mjs) (Node unit/integration tests)
  - [`test_event_timeline_bridge_browser.mjs`](../../../../../poc/map/server/avalon/test_event_timeline_bridge_browser.mjs) (offline Playwright browser tests at `1366px` and `320px`)

### Key invariants implemented

1. **One synchronized timeline (no second time bar):** Extends the existing `.clock` panel and re-attaches `#event-timeline-strip` cleanly whenever `clock()` replaces `.clock.innerHTML`. Browser tests assert `document.querySelectorAll(".clock").length === 1` and `document.querySelectorAll(".clock input[type='range']").length <= 1`.
2. **Default to arrival for drive trips + jump buttons:** `computeTimelineBounds` defaults drive plans to `arrival_utc`. `Arrival`, `Observe`, and `End` buttons jump the synchronized instant while displaying `America/St_Johns` tooltips.
3. **Scrubber immutability:** Scrubbing or jumping updates `selectedInstantUtc`, overlays, pin badges, and side-by-side times without mutating `activePlan.interval` (enforced by `Object.freeze` deep-clone and verified in both Node and Playwright tests).
4. **Distant events show geometry only (no clamping, no fabricated weather):** `evaluateWeatherCoverageGap` requires an exact UTC match in the weather timeline. Out-of-coverage instants return `mode: "geometry-only"`, `weatherValidUtc: null`, `clampedToNearestForecast: false`, `fabricatedWeather: false`, and query `POST /avalon/weather/check-schedule` (with `AbortController` + monotonic sequence guard) for the next useful check time in UTC and `America/St_Johns`.
5. **Restore instant on hide/reopen:** `MutationObserver` on `data-avalon-timeline` saves `selectedInstantUtc` when hidden and restores the exact instant (in-range or distant) upon reopening.
6. **Independent Event & Weather toggles + Cloud legend:** `Event overlay`, `Weather overlay`, and `Cloud field` toggle independently; toggling cloud preserves other active weather layers and keeps one model per variable. Missing/masked cells use a distinct diagonal amber hatch and dashed border both on-canvas and in `#event-cloud-legend`, unmistakable from `0% (clear)`.
7. **Event-class overlays:** Solar eclipses distinguish `partial` / `annular` / `total` with path limits, centreline, shadow interpolation, and contact phases; lunar eclipses show local phase and horizon visibility; expired aurora activity is hidden (`overlayVisible: false`, 0 draw calls) with recheck time; planets/comets/deep sky render bearing vectors and altitude readouts; meteor showers render radiant starburst vectors; occultations/passes render time-resolved tracks when available.
8. **ADR 0001 / ADR 0002 & privacy:** Session-memory only (`localStorage`, `sessionStorage`, cookies, IndexedDB, and Cache Storage all empty on load); `probability_claim_status: "uncalibrated-withheld"`; `silent_fallback_permitted: false`.

## Comparison vs. pinned M5 replay (`#739`)

| Aspect | Pinned M5 replay (`#739`) | M6.6.1 Event-to-map & synchronized timeline (`#843`) |
|---|---|---|
| Timeline & event coupling | Weather-only scrubber with fixed replay hours | One synchronized timeline carrying setup/event bounds, `Arrival`/`Observe`/`End` jumps, side-by-side `America/St_Johns` + actual weather valid time, and distant-date navigation |
| Distant events | Clamped or unsupported outside retained cache window | `geometry-only` mode with explicit weather gap, zero clamping, zero fabricated weather, and next useful check time from `weather_check_schedule.py` |
| Event-class overlays | Separate modal dialog text only | On-map Design A overlays (solar eclipse path/limits/centreline/shadow/contacts, lunar phase/horizon, aurora N sector with expired hiding, bearing/radiant vectors, occultation/pass track) |
| Cloud missing vs 0% | No dedicated missing-vs-clear hatch legend | Distinct amber crosshatch canvas overlay & legend swatch for missing/masked cells vs `0% (clear)` swatch; one model per variable |
| Overlay independence | No independent Event/Weather toggle | Separate `Event overlay`, `Weather overlay`, and `Cloud field` toggles |

Reference M5 replay contract (`docs/experiments/m5/v4/replay/README.md`) was **not** modified; `#739` remains explicitly opt-in inside `#825`.

## Verification results

All checks ran locally with zero outbound network requests and $0 spend:

| Command / Suite | Result |
|---|---|
| `node --test poc/map/server/avalon/test_event_timeline_bridge.mjs test_plan_entry.mjs test_plan_binding.mjs test_observing_plan.mjs` | **29 passed, 0 failed** |
| `node --test poc/map/server/avalon/test_event_timeline_bridge_browser.mjs test_plan_entry_browser.mjs` (offline Playwright, `1366px` & `320px`) | **6 passed, 0 failed**, `externalRequests: 0`, `pageErrors: 0` |
| Python unit tests (`test_event_index`, `test_weather_check_schedule`, `test_observing_plan`) | **31 passed, 0 failed** (`0.322s`) |

## Acceptance check mapping

| Acceptance check (#843) | Evidence |
|---|---|
| Distant event shows geometry only; scrubbing in-range updates chart/map without changing observing window | Verified in `test_event_timeline_bridge.mjs` and live browser `test_event_timeline_bridge_browser.mjs` (`1366px` & `320px`): `2027-08-02` solar eclipse shows `mode: "geometry-only"`, `weatherValidUtc: null`, `clampedToNearestForecast: false`, `fabricatedWeather: false`, next useful check `2027-07-18T09:00:00Z` from `/avalon/weather/check-schedule`; scrubbing/jumping preserves `plan.interval` strictly unchanged. |
| Missing or stale input explicitly marked unavailable; no silent fixture fallback | Verified for null/missing event, mid-hour missing forecast instant, expired NOAA OVATION aurora (hidden, 0 draw calls, recheck time visible), and missing path geometry (`unavailableGeometry` array). `silent_fallback_permitted: false`. |
| Automated regression checks; distinguish provider vs simulation; no uncalibrated probabilities | All fixtures labeled `simulation` or `retained` (expired); `probability_claim_status: "uncalibrated-withheld"`; 29 Node + 6 Playwright + 31 Python tests pass. |
| Design A controls (arrival default, Arrival/Observe/End, single scrubber, hide/restore, cloud legend missing vs 0%, one model per variable, independent toggles) | All verified in both Node unit tests and offline Playwright tests at `1366px` and `320px`. |

## Limitations and handoff notes for M6.6.2 (#847)

- **Synthetic/retained local event fixtures:** The built-in `BRIDGE_EVENT_FIXTURES` are explicitly labeled simulated/retained geometry records (no live NASA/SWPC network fetches). Live provider adapter integration should feed `window.AvalonEventBridge.setEvent(...)` with verified `evidence_kind` and `expires_utc`.
- **Pre-existing `#825` mobile chip width note:** On `Trip` view at `320px`, `#plan-entry-views-chip` (owned by `plan_entry.css` from `#825`) has `white-space: nowrap` and extends 5 px past `320px` (`right: 325px`) once a plan is active. All M6.6.1 bridge elements (`#event-overlay-controls`, `#event-timeline-strip`, `#event-cloud-legend`, `#event-list-dialog`) fit within `320px` with zero overflow, and Map view has zero document overflow at both `1366px` and `320px`.
- **Environment note:** Browser tests used `/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python` and Playwright from `/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/web/node_modules/playwright/index.mjs`. Note that `wn3_refresh.py` emits benign `ResourceWarning: unclosed database` warnings in `test_weather_check_schedule` (pre-existing).
- **Handoff for #847 (M6.6.2):** Consume `window.AvalonEventBridge.getState()` alongside `window.AvalonPlan` to render the unified go / wait / stay-home explanation card synchronized to `selectedInstantUtc`, keeping `geometry-only` distant events free of weather claims and preserving `uncalibrated-withheld` status.

## Reproduction commands

Run from `/Users/tusharsariya/Projects/advancedWeather-843-m6`:

```sh
# 1. Node unit & integration tests (M6.6.1 + M6.1 regressions)
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_event_timeline_bridge.mjs \
  poc/map/server/avalon/test_plan_entry.mjs \
  poc/map/server/avalon/test_plan_binding.mjs \
  poc/map/server/avalon/test_observing_plan.mjs

# 2. Offline Playwright browser tests at 1366px and 320px
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_event_timeline_bridge_browser.mjs \
  poc/map/server/avalon/test_plan_entry_browser.mjs

# 3. Related Python backend tests
PYTHONPATH=poc/map/server:. \
  /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest \
  poc.map.server.avalon.test_event_index \
  poc.map.server.avalon.test_weather_check_schedule \
  poc.map.server.avalon.test_observing_plan
```
