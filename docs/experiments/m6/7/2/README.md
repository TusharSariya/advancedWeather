# M6.7.2 · Test phone, desktop, privacy and offline replay

December 23, 2026 · [Issue #850](https://github.com/TusharSariya/advancedWeather/issues/850) · [Parent #824](https://github.com/TusharSariya/advancedWeather/issues/824) · Upstream [#848](https://github.com/TusharSariya/advancedWeather/issues/848) · Downstream #851 (M6.7.3) · Design A evidence for [#823](https://github.com/TusharSariya/advancedWeather/issues/823) · [V4 proposal](https://github.com/Tusharsariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `aa125cf07648b5f61119c6cb978734673b01e8dc` (`origin/master`).
Cost: **$0 spend**, offline/local loopback only, **0 external network requests**, **0 provider requests**, **0 raw provider payloads committed**.

## Summary

M6.7.2 runs an integrated end-to-end Playwright browser, privacy, keyboard-navigation, and warm offline replay verification suite across the Avalon M6 app at **320 CSS px** (phone) and **1366 CSS px** (desktop), and fixes **five real CSS overflow, overlap, and stacking defects** uncovered during live viewport testing:

1. **320px `#plan-entry-views-chip` overflow (`plan_entry.css`):** Pre-existing `5px` horizontal overflow (`325.3 > 320`) on Compare and Trip views when displaying `Map:unavailable · Compare:unavailable · Trip:unavailable`. Fixed by replacing `white-space: nowrap` with `max-width: 100%; white-space: normal; overflow-wrap: anywhere; box-sizing: border-box;`.
2. **320px Design A `.alt-dock` vs `#trip-map-explainer` overlap (`trip_decision_view.css` & `site_alternatives.css`):** Once a routing dataset loads, `.alt-dock` widens to `118px` (`left: 194, right: 312`), overlapping `#trip-map-explainer` (`left: 8, right: 206` under `right: 114px`) by `12×44 px`. Fixed at `@media (max-width: 700px)` by shifting `#trip-map-explainer` to `right: 132px` (`right: 188px`) and keeping `.alt-toggle-btn` compact (`font-size: 10.5px; padding: 4px 8px; max-width: 118px; text-overflow: ellipsis`).
3. **320px compact timeline crowding & pin occlusion (`event_timeline_bridge.css`):** With an active event plan, `#event-timeline-strip` grew to `269px` inside `.clock` (pushing `.clock` up to `y=318`), leaving zero unobstructed map space between `#event-overlay-controls` and `#trip-map-explainer` and covering all three pins. Also, `#event-overlay-controls` (`top: 162px`) intercepted clicks on `#device-location-toggle` (`t=159..203`). Fixed at `@media (max-width: 700px)` by capping `data-avalon-timeline="compact"` `.event-timeline-strip` at `max-height: 96px; overflow-y: auto; overscroll-behavior: contain;`, tightening `#event-overlay-controls` padding/gap, and positioning it at `top: max(208px, calc(env(safe-area-inset-top) + 200px))` (with `.alt-route-callout` nudged to `top: max(268px, ...)`).
4. **1366px `#trip-map-explainer` covering `#point-tools` (`trip_decision_view.css`):** On desktop Map view, `#trip-map-explainer` (`top: 116px; right: 8px; z-index: 24`) covered `#point-tools` (`top: 112px; right: 8px; z-index: 10`), intercepting clicks on **Use my location**. Fixed by shifting desktop `.tme-card` to `top: 158px` and updating its `max-height` calculation to `calc(100dvh - var(--avalon-clock-height, 96px) - var(--avalon-credit-offset, 24px) - 228px)`.
5. **320px `#device-location` popover stacking (`device_location.css`):** When **Use my location** opened on phone viewport, the `#device-location` dialog expanded beneath `#site-alternatives-callout` (`z-index: 12`), intercepting clicks on **Locate once**. Fixed with `#point-tools:has(#device-location:not([hidden])) { z-index: 40; }` so the active popover sits cleanly above passive map callouts only while open.

## Inputs and dated references

| Input | Kind | Dates / Window (UTC) | Role in M6.7.2 |
|---|---|---|---|
| St. John's (`st-johns`) & Whitbourne (`whitbourne`) public anchors | Synthetic / simulation Design A cases | Cutoff `2026-12-23T21:00:00Z`, window `2026-12-23T22:00:00Z`–`2026-12-23T23:00:00Z`, depart `2026-12-23T21:25:00Z`, deadline `2026-12-24T01:00:00Z` | Route geometry, viewing cones, live `POST /avalon/v4/live-decision`, town/basemap switching |
| Event list scenarios (`#event-list-open`) | Synthetic / local server routes | In-range eclipse `2026-12-23T21:00:00Z`–`23:00:00Z`; distant eclipse next check `2027-07-18T09:00:00Z`; expired aurora | Single-timeline Arrival/Observe/End jumps, distant geometry-only gap, expired aurora suppression |
| Expired saved plan gate fixture | Synthetic negative fixture | Expiry `2026-12-23T01:00:00Z`, next check `2026-12-24T01:30:00Z` | Proves reopened expired plan withholds advice, hides departure CTA, displays `America/St_Johns` next check |
| Mock GPS fix | Synthetic browser geolocation | `lon: -52.73419, lat: 47.58127, accuracy: 25 m`, `timestamp: Date.now()` | Exercises denied GPS (`code: 1`), mock fix UI display (`America/St_Johns`), reload discard, opt-in redaction, and zero-leak audit |
| Warm offline cache & stale/missing `/frame` fixtures | Intercepted local loopback replay | Server #1 primed (`46` assets), stopped; Server #2 injected expired snapshot (`expires: 2026-12-22T00:00:00Z`) | Verifies warm offline restart (`0` external/provider calls) and explicit gap display for missing (`404`) and stale/expired (`200 {why: ...}`) cache entries |

All automated runs distinguish measured/retained local server behavior from simulated scenarios. **No live field observations, raw provider payloads, private coordinates, or calibrated trip-success probability claims are included.**

## Changed files

- [`poc/map/server/avalon/plan_entry.css`](../../../../../poc/map/server/avalon/plan_entry.css): Fixed 320px `#plan-entry-views-chip` `5px` horizontal overflow (`max-width: 100%; white-space: normal; overflow-wrap: anywhere; box-sizing: border-box;`).
- [`poc/map/server/avalon/event_timeline_bridge.css`](../../../../../poc/map/server/avalon/event_timeline_bridge.css): Mobile compact timeline cap (`max-height: 96px; overflow-y: auto;`), tighter `#event-overlay-controls`, and cleared `#point-tools` (`top: max(208px, ...)`).
- [`poc/map/server/avalon/trip_decision_view.css`](../../../../../poc/map/server/avalon/trip_decision_view.css): Cleared desktop `#point-tools` (`top: 158px;`) and cleared mobile `.alt-dock` (`right: 132px;`).
- [`poc/map/server/avalon/site_alternatives.css`](../../../../../poc/map/server/avalon/site_alternatives.css): Compact mobile `.alt-toggle-btn` (`max-width: 118px; font-size: 10.5px;`) and nudged mobile `.alt-route-callout` below `#event-overlay-controls` (`top: max(268px, ...)`).
- [`poc/map/server/avalon/device_location.css`](../../../../../poc/map/server/avalon/device_location.css): Raised `#point-tools` to `z-index: 40` only while `#device-location` popover is open so **Locate once** is never intercepted.
- [`poc/map/server/avalon/test_m6_device_privacy_offline_browser.mjs`](../../../../../poc/map/server/avalon/test_m6_device_privacy_offline_browser.mjs): Net-new comprehensive Playwright verification suite covering Design A (`320px` and `1366px`, drawer closed and open), keyboard navigation, GPS denial and mock fix, privacy audit across network/logs/DOM/storage, warm offline restart (stopped server), and stale/missing cache gap checks.

## Verification results

### All 6 M6 browser suites (sequential, `--test-concurrency=1`)

| Suite | Result |
|---|---|
| `test_m6_device_privacy_offline_browser.mjs` | **4 passed, 0 failed** (`phone-320`, `desktop-1366`, `warm offline restart`, parent) |
| `test_event_timeline_bridge_browser.mjs` | **3 passed, 0 failed** (`1366px`, `320px`, parent) |
| `test_plan_entry_browser.mjs` | **3 passed, 0 failed** (`1366px`, `320px`, parent) |
| `test_plan_persistence_browser.mjs` | **3 passed, 0 failed** (`1366px`, `320px`, parent) |
| `test_site_alternatives_browser.mjs` | **3 passed, 0 failed** (`1366px`, `320px`, parent) |
| `test_trip_decision_view_browser.mjs` | **3 passed, 0 failed** (`1366px`, `320px`, parent) |
| **Total** | **19 passed, 0 failed, 0 skipped** (`106.1 s`) |

### Sanitized Design A & layout measurements (for [#823](https://github.com/TusharSariya/advancedWeather/issues/823))

| Viewport | State | `docScrollWidth / vw` | Clipped controls | Chrome overlap | `.clock` count / range inputs | Preset pin occlusion | Uncalibrated % claim |
|---|---|---|---|---|---|---|---|
| `320×680` | `map-initial` (drawer closed) | `320 / 320` | `0` | `none` | `1 / 0` | St. John’s (`305..333`): clear; Whitbourne (`345..372`): clear | `false` |
| `320×680` | `map-design-a` (overlays + route + cones + decision) | `320 / 320` | `0` | `none` | `1 / 0` | St. John’s (`305..333`): clear; Whitbourne (`345..372`): clear | `false` |
| `320×680` | `compare-views-chip` (longest unavailable text) | `320 / 320` | `0` | N/A | `1 / 1` | N/A | `false` |
| `320×680` | `trip-open` (`#trip-v4-slot` first, decision + persistence) | `320 / 320` | `0` | N/A | `1 / 1` | N/A | `false` |
| `1366×826` | `map-initial` (drawer closed) | `1366 / 1366` | `0` | `none` | `1 / 0` | St. John’s (`321..356`): clear; Whitbourne (`492..526`): clear | `false` |
| `1366×826` | `map-design-a` (overlays + route + cones + decision) | `1366 / 1366` | `0` | `none` | `1 / 0` | St. John’s (`289..324`): clear; Whitbourne (`460..494`): clear | `false` |
| `1366×826` | `compare-views-chip` (longest unavailable text) | `1366 / 1366` | `0` | N/A | `1 / 1` | N/A | `false` |
| `1366×826` | `trip-open` (`#trip-v4-slot` first, decision + persistence) | `1366 / 1366` | `0` | N/A | `1 / 1` | N/A | `false` |

Before/after highlights at `320×680`:
- `#plan-entry-views-chip`: `325.3px` (overflow `true`) -> `<= 320px` (overflow `false`).
- `#trip-map-explainer` vs `.alt-dock` with loaded routing dataset: `12×44 px` overlap (`194 < 206`) -> `0 px` overlap (`right: 188px` vs `left: 194px`).
- Map open vertical band with Design A overlays active: `-2 px` (overlap between `#event-overlay-controls` and `#trip-map-explainer`, all pins covered) -> clean non-overlapping vertical stack with both town pins unobstructed.

### Keyboard audit (both `320px` and `1366px`)

- Plan modal (`#plan-entry-dialog`): `Enter` opens, `Escape` closes and restores focus to `#plan-entry-open` (`planModalEscapeRestoresFocus: true`).
- Alternatives dock (`#site-alternatives-panel`): `Enter` opens, `ArrowDown` + `Enter` selects option while staying on Map view (`altPanelArrowEnterStayOnMap: true`).
- Trip drawer (`variant=C`): consecutive `Tab` presses advance across persistence/decision controls with zero keyboard traps (`tripTabMovesWithoutTrap: true`).

### Privacy & storage audit (both `320px` and `1366px`)

| Metric | `phone-320` | `desktop-1366` |
|---|---|---|
| HTTP requests audited | `187` | `187` |
| External (non-loopback) requests | `0` | `0` |
| Provider host requests | `0` | `0` |
| Coordinate leaks in HTTP URLs / POST bodies | `0` | `0` |
| Coordinate leaks in console / page logs | `0` | `0` |
| Coordinate leaks in DOM text | `0` | `0` |
| Unsaved GPS fix discarded on reload | Verified (`origin === "preset"`) | Verified (`origin === "preset"`) |
| Opt-in save redacts coordinates | Verified (`requires_location_reconfirm: true`) | Verified (`requires_location_reconfirm: true`) |
| `avalon.m6.savedPlans.v1` removed on delete | Verified (`hasKey: false`) | Verified (`hasKey: false`) |
| `sessionStorage` / cookies / IndexedDB / Cache Storage | `0 / "" / 0 / 0` | `0 / "" / 0 / 0` |

Note: `localStorage` contains only `avalon.panels.v1` after toggling the Layers drawer (existing UI panel preference `{"pinned":false,"timeline":"compact","height":260}`); zero coordinates or plan records ever enter that key.

### Warm offline restart & stale/missing cache replay

- **Warm cache entries primed from Server #1:** `46` assets cached in browser test harness.
- **After stopping Server #1 (`SIGTERM`):** Page reloads offline with **`0` external requests** and **`0` provider requests**.
- **Missing cache entry (`404` on `/frame`, `2` misses):** Legend explicitly displays `Cloud cover · Missing cache entry on warm offline replay` and `Wind · Missing cache entry on warm offline replay` — zero silent fixture fallback.
- **Stale/expired injection (Server #2, `2` `/frame` hits with `expires: 2026-12-22T00:00:00Z`):** Legend explicitly displays `Cloud cover · Expired local cache entry (stale snapshot)` and `Wind · Expired local cache entry (stale snapshot)` — zero silent fixture fallback and zero uncalibrated probability claims.

## Comparison vs. pinned M5 replay (`#751` / `#739`)

| Aspect | M5 `#751` / `#749` pinned replay | M6.7.2 integrated Avalon journey (`#850`) |
|---|---|---|
| Scope of browser verification | Pinned `#739` replay (`v4_trip.mjs`) and legacy Map/Compare/Trip panels | Full M6 journey: Plan Entry, Event Timeline Bridge, Site Alternatives + viewing cones, Live V4 Trip Decision, Opt-in Plan Persistence & Recheck |
| Viewport & Design A checks | Basic overflow checks without Design A overlays | Strict `320×680` & `1366×826` clipping, chrome overlap, pin occlusion, basemap switching, and single-timeline assertions |
| Privacy & offline restart audit | Static local fixtures only | Full request/body/log/DOM/storage coordinate-leak audit, GPS denial + mock fix + reload discard, stopped-server warm offline replay, and stale/missing cache gap injection |
| Pinned replay integrity | Baseline `article.firstElementChild` (`#trip-v4-slot`) | Unmodified and verified intact as `article.firstElementChild` |

## Limitations and handoff notes for #851 (M6.7.3)

- **Synthetic vs. live field evidence:** Offline replay uses local synthetic/retained fixtures and an intercepted warm browser cache. Live field validation across real observing nights, real road closures, and real calibrated trip-success probabilities remain outside this $0 offline verification baseline.
- **Duplicate base town pin vs. alternative pin at `320px`:** At `320×680`, when a routing dataset includes `whitbourne`, the interactive `alt-pin` (`min-height: 44px`) sits at the exact same Whitbourne geographic coordinate as the base `.pin` label, partially overlapping the base label (not chrome obscuring a pin). Both remain reachable via the Alternatives list/keyboard.
- **Transient timing note:** During initial test authoring, one run saw a `12s` timeout waiting on the distant eclipse weather gap response immediately after switching events; the subsequent full sequential run (`19/19`) passed cleanly in `106s`. If CI runs under heavy load, consider adding `--test-concurrency=1`.
- **Handoff for M6.7.3 (`#851`):** All 6 M6 browser suites pass `19/19` at both `320px` and `1366px` with zero clipping, zero chrome overlap, zero coordinate leaks, zero provider calls on warm offline replay, and explicit gaps for stale/missing cache entries. Ready for final milestone acceptance review and documentation reconciliation.

## Reproduction commands

```bash
# 1. Run all 6 M6 browser suites sequentially (zero external network, $0 spend)
AVALON_EMIT_EVIDENCE=1 /opt/homebrew/bin/node --test \
  --test-concurrency=1 --test-timeout=60000 \
  poc/map/server/avalon/test_m6_device_privacy_offline_browser.mjs \
  poc/map/server/avalon/test_plan_persistence_browser.mjs \
  poc/map/server/avalon/test_trip_decision_view_browser.mjs \
  poc/map/server/avalon/test_site_alternatives_browser.mjs \
  poc/map/server/avalon/test_event_timeline_bridge_browser.mjs \
  poc/map/server/avalon/test_plan_entry_browser.mjs

# 2. Check diff whitespace against base SHA
git diff --check aa125cf07648b5f61119c6cb978734673b01e8dc..HEAD
```
