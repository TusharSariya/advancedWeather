# M6.6.2 · Show a decision and ranked alternatives in Trip

December 23, 2026 · [Issue #847](https://github.com/TusharSariya/advancedWeather/issues/847) · [Parent #823](https://github.com/TusharSariya/advancedWeather/issues/823) · Upstream [#841](https://github.com/TusharSariya/advancedWeather/issues/841), [#843](https://github.com/TusharSariya/advancedWeather/issues/843), [#845](https://github.com/TusharSariya/advancedWeather/issues/845) · Downstream #848 (M6.6.3), #849 (M6.7.1) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `b414f1a0a73af824ec0ebd53d82a7252e3ad93da` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 external network requests**, **0 provider bytes**.

## Summary

M6.6.2 connects the live V4 decision engine (`POST /avalon/v4/live-decision`, [#845](https://github.com/TusharSariya/advancedWeather/issues/845)) to two synchronized surfaces:

1. **Live V4 Trip decision panel** (`#trip-decision-slot`), mounted inside Trip view (`variant=C`) **after** `#trip-v4-slot` so `#trip-v4-slot` stays `article.firstElementChild` and the pinned M5 `#739` replay remains explicitly separate.
2. **Design A compact map explanation card** (`#trip-map-explainer`), visible on the Map view (`data-avalon-view="map"`) **even when the Trip drawer is collapsed**, distinguishing the **V4 choice** from the **inspected site**, showing a grounded same-time comparison vs. home, giving equal prominence to `drive`, `stay`, `wait`, and `abstain` (insufficient evidence), and clearing stale advice immediately on expiry or plan change while showing the next useful weather check time in `America/St_Johns`.

## Inputs and dated references

| Input | Kind | Dates / Window (UTC) | Role in M6.6.2 |
|---|---|---|---|
| St. John's (`st-johns`) & Whitbourne (`whitbourne`) public anchors | Synthetic / simulation decision cases | Decision cutoff `2026-12-23T21:00:00Z`, common window `2026-12-23T22:00:00Z`–`2026-12-23T23:00:00Z`, return deadline `2026-12-24T01:00:00Z` | Live `POST /avalon/v4/live-decision` browser verification for `drive`, `wait`, `stay`, and `abstain` (unknown access) |
| Grounded cloud cover difference fixture | Retained-label comparison input (`simulation` test harness) | Valid `2026-12-23T22:00:00Z` (`Dec 23, 2026, 18:30 NST`) | `Whitbourne 82.8% vs St. John’s 99.0% (−16.2 pp total cloud) · HRDPS total cloud` with explicit non-probability disclaimer |
| Grounded eclipse phase comparison fixture | Provider-label comparison input (`simulation` test harness) | Valid `2026-08-12T17:45:00Z` | `Total at Whitbourne vs Partial at St. John’s eclipse` (positive event-phase comparison case) |
| Next useful weather check & expiry fixture | Synthetic schedule metadata | Expiry `+60 s` jumped to `+5 min`, next check `2026-12-24T01:30:00Z` | Proves clock-driven expiry (`pageshow`) clears stale advice immediately and shows `Next check:` in `America/St_Johns` |
| Unknown-access & negative-case inputs | Synthetic negative fixtures | Cutoff `2026-12-23T21:00:00Z` | Proves `access_status: "unknown"` returns `abstain` and hides leave-by, arrival, itinerary, and departure CTA |
| `EventTimelineBridge` `pinComparison` | Runtime synchronized input | Exact same absolute UTC instant | Live cloud-percentage-point comparison without mixing hours across sites; missing/masked cells report unavailable |

All automated browser tests use synthetic/local inputs against the live local FastAPI `POST /avalon/v4/live-decision` endpoint. **No live field observations or calibrated trip-success probabilities are claimed.**

## Changed files

- [`trip_decision_view.mjs`](../../../../../poc/map/server/avalon/trip_decision_view.mjs):
  - Pure validation/formatting/privacy helpers (`canShowDepartureAdvice`, `buildGroundedComparison`, `buildEvidenceIndex`, `resolveReasonEvidenceLink`, `resolveLookDirection`, `resolveNextCheck`, `validateLiveDecisionResponse`, `assertNoForbiddenPayloadContent`, `assertNoUncalibratedProbabilityText`, `formatUtcToStJohns`).
  - Headless `createTripDecisionController` with `AbortController` + monotonic sequence race guard, origin-change detection and immediate stale-advice clearing, clock-driven expiry scheduling, zero silent fixture fallback, and strict ADR 0001 / ADR 0002 guards.
  - Browser `mountTripDecisionView` mounting both `#trip-decision-slot` (Trip drawer) and `#trip-map-explainer` (Design A compact map card), synced with `window.AvalonPlanStore`, `window.AvalonSiteAlternatives`, and `window.AvalonEventBridge`, exposed as `window.AvalonTripDecision`.
- [`trip_decision_view.css`](../../../../../poc/map/server/avalon/trip_decision_view.css): Equal-prominence styling for `drive`, `stay`, `wait`, `abstain`, and `cleared` states; responsive layout clearing all controls and map pins at both `1366px` desktop and `320px` mobile.
- [`routes.py`](../../../../../poc/map/server/avalon/routes.py): Additive `GET /trip_decision_view.css` and `GET /trip_decision_view.mjs` static asset routes under existing `guard(request)` and CSP/`no-store`/`nosniff` headers (`+2` lines).
- [`index.html`](../../../../../poc/map/server/avalon/index.html): Minimal additive stylesheet link, `<div id="trip-decision-slot"></div>` placed immediately after `#trip-v4-slot`, and `mountTripDecisionView` bootstrap (`+9/-1` lines).
- Tests:
  - [`test_trip_decision_view.mjs`](../../../../../poc/map/server/avalon/test_trip_decision_view.mjs) (Node unit tests)
  - [`test_trip_decision_view_browser.mjs`](../../../../../poc/map/server/avalon/test_trip_decision_view_browser.mjs) (offline Playwright tests hitting live `POST /avalon/v4/live-decision` at `1366px` and `320px`)

## Trip & Design A map-explanation contract

- **Trip drawer panel (`#trip-decision-panel`):**
  - Mounted in `#trip-decision-slot` immediately after `#trip-v4-slot` (`article.firstElementChild.id === "trip-v4-slot"` preserved).
  - Explicitly labeled `Separate from #739 pinned replay above`.
  - When `status === "decided"` and `action === "drive"` with `access_status === "verified_open"`, renders full itinerary: **action**, **leave-by**, **arrival**, **setup**, **viewing interval**, **look direction** (azimuth/altitude/compass or explicit unavailable status without inventing bearings), **return time** & deadline (all displayed in `America/St_Johns` with UTC provenance), and a map-focus CTA.
  - When `access_status === "unknown"`, `action === "abstain"`, or advice is stale/expired, **hides** `#tdv-itinerary`, leave-by time, and `#tdv-departure-cta`, displaying `#tdv-departure-withheld` with the missing evidence details.
  - Displays **ranked alternatives** with paired margins vs. home, **unresolved** and **excluded** alternatives with exact reasons, **assumptions** (utility formula, prices, switch hurdle, error allowances, path hypotheses evaluated/missing, cutoff UTC), and a navigable **traceable evidence ledger** (`#tdv-evidence-index`) linked from every reason.
- **Design A compact map explanation (`#trip-map-explainer`):**
  - Visible on Map view (`data-avalon-view="map"`) when Trip is collapsed; hidden in Compare/Trip and focus mode (`data-avalon-focus="true"`).
  - Uses a `Details` button (`aria-label="Open full decision details"`) that opens Trip view without colliding with the top navigation `Trip` button.
  - Shows **V4 choice** separately from **Inspecting** site, grounded same-time comparison (`cloud_pp` or `eclipse_phase` or explicit unavailable), equal-prominence action badge (`Drive`, `Stay`, `Wait`, `Insufficient evidence`, or `Expired`/`Plan changed`), next useful check on cleared/abstain states, and mandatory notice: `Cloud cover is not a success probability (uncalibrated withheld).`
  - **Responsive positioning verified at `1366px` and `320px`:**
    - Desktop (`1366×826`): docked top-right below `.zoom` (`top: 116px; right: 8px; width: min(336px, calc(100vw - 16px))`), zero overlap with any overlay or map pin.
    - Mobile (`320×680`): compact bottom-left strip (`left: 8px; right: 114px; max-height: 80px; bottom: calc(var(--avalon-clock-height) + var(--avalon-credit-offset) + 12px)`), verified clear of `.alt-dock`, `.clock`, `.event-overlay-controls`, and all Avalon Peninsula pins (`St. John’s`, `Whitbourne`, `alt-west-sim`).

## Comparison vs. pinned M5 `#739` Trip UI

| Aspect | Pinned M5 `#739` replay (`/avalon/trip-v4`) | M6.6.2 Live V4 Trip decision & Design A card (`#847`) |
|---|---|---|
| Endpoint & input coupling | Static two-town replay; ignores Trip origin, map pin, and scrubber | Live `POST /avalon/v4/live-decision`; reruns on origin/plan change via `AbortController` + monotonic sequence |
| Visibility when Trip is collapsed | Hidden inside Trip drawer | Design A compact card (`#trip-map-explainer`) remains visible on Map view |
| V4 choice vs. inspected site | Not differentiated on map | Explicitly separates `V4 choice:` from `Inspecting:`, synced with `#841` (`site_alternatives.mjs`) |
| Same-time comparison vs. home | Synthetic timing utility only | Grounded same-time `cloud_pp` (`−16.2 pp`) or `eclipse_phase` (`Total vs Partial`) from `#843` or explicit context, with non-probability disclaimer |
| Unknown access | Static replay flags | Explicitly shows missing access evidence and hides leave-by, arrival, itinerary, and departure CTA |
| Expiry & plan change | Retained replay expiry notice only | Immediately clears stale advice on `pageshow`/timer expiry or `avalon:planchange`, showing next useful check in `America/St_Johns` |
| Evidence linking | Inline prose notes | Every reason links to an anchored row in `#tdv-evidence-index` |

Pinned M5 replay contract (`#739` / `v4_trip.mjs`) was **not** modified and remains intact as `article.firstElementChild` (`#trip-v4-slot`).

## Verification results

All checks ran locally with zero outbound network requests and $0 spend:

| Command / Suite | Result |
|---|---|
| `/opt/homebrew/bin/node --test poc/map/server/avalon/test_trip_decision_view.mjs poc/map/server/avalon/test_site_alternatives.mjs poc/map/server/avalon/test_event_timeline_bridge.mjs poc/map/server/avalon/test_plan_entry.mjs poc/map/server/avalon/test_plan_binding.mjs` | **34 passed, 0 failed** |
| `/opt/homebrew/bin/node --test poc/map/server/avalon/test_trip_decision_view_browser.mjs poc/map/server/avalon/test_site_alternatives_browser.mjs poc/map/server/avalon/test_event_timeline_bridge_browser.mjs poc/map/server/avalon/test_plan_entry_browser.mjs` | **12 passed, 0 failed** (offline Playwright at `1366px` and `320px`; `externalRequests: 0`, `pageErrors: 0`) |
| `/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python -B -m unittest poc.map.server.avalon.test_v4_live_decision` | **14 passed, 0 failed** (`0.134s`) |

During browser integration verification, two real UI collisions were caught and fixed before committing:
1. On `320×680` mobile, `#trip-map-explainer` initially sat over the Avalon Peninsula map pins (intercepting `.alt-pin[data-site-id="alt-west-sim"]` in `test_site_alternatives_browser.mjs`). Fixed by positioning the mobile compact card as an `80px`-capped strip in the bottom-left clear of pins and `.alt-dock`.
2. The compact card's button was initially labeled `Trip` (`aria-label="Open Trip decision details"`), causing strict-mode ambiguity with the top nav `Trip` button across existing M6 Playwright tests. Renamed to `Details` (`aria-label="Open full decision details"`).

## Acceptance check mapping

| Acceptance check (#847) | Evidence |
|---|---|
| Changing origin reruns the decision | Verified in Node unit test (aborts slow older `st-johns` fetch, ignores stale resolution, applies newer `whitbourne` decision) and Playwright browser test (`avalon:planchange` with `origin.site_id: "whitbourne"` triggers a fresh `POST /avalon/v4/live-decision` updating Trip & map card atomically). |
| Unknown access displays missing evidence and hides unsupported departure advice | Verified by `canShowDepartureAdvice` unit tests and live Playwright browser test sending `access_status: "unknown"` to `POST /avalon/v4/live-decision`: returns `action: "abstain"`, renders `#tdv-departure-withheld` explaining unknown access, and hides `#tdv-itinerary`, leave-by, and `#tdv-departure-cta`. |
| Missing/stale/expired inputs explicitly mark unavailable evidence; zero silent fixture fallback | Verified on initial load (0 unrequested POSTs, empty storage), HTTP 400 error handling, and clock-driven `pageshow` expiry clearing advice immediately and showing `Next check:` in `America/St_Johns`. `demo_fallback_used: false`, `silent_fallback_permitted: false`. |
| Automated regression checks; distinguish provider output vs simulations; no uncalibrated probability claims | Verified across 34 JS unit + 12 Playwright browser + 14 Python tests. Evidence badges separate `simulation`, `retained`, `provider`, and `unknown`. `probability_claim_status: "uncalibrated-withheld"` and regex guard rejects `% chance/probability/likelihood/odds/success`. |
| Design A: compact map explanation visible when Trip is collapsed; same-time grounded diff; V4 choice vs inspected site; equal prominence for `wait`/`stay`/`abstain`; expiry clears stale advice & shows next check | Verified in `test_trip_decision_view_browser.mjs` at `1366px` and `320px` for `drive`, `wait`, `abstain`, and `expired` states, with both `cloud_pp` (`−16.2 pp`) and `eclipse_phase` (`Total vs Partial`), zero overlap with existing controls, and zero horizontal overflow. |

## Limitations and handoff notes

- **Simulated vs. field evidence:** Live browser tests exercise synthetic/local scenarios through the real FastAPI `POST /avalon/v4/live-decision` engine. No real-time provider downloads or held-out field calibration are included in this $0 offline baseline.
- **No default request builder auto-fired on page load:** To preserve ADR 0002 zero-silent-fallback and zero-unrequested-fetch behavior, `window.AvalonTripDecision` stays in `idle` until a caller or plan workflow calls `evaluate(...)` or registers `setRequestBuilder(...)`.
- **Handoff for M6.6.3 (#848):** Wire `window.AvalonTripDecision.setRequestBuilder(...)` to the live local plan/routing/weather-scenario pipeline so every user-edited plan automatically evaluates and populates `#trip-decision-panel` and `#trip-map-explainer` with end-to-end provenance links, and add the accessibility/focus/keyboard audit across both compact and expanded states.
- **Handoff for M6.7.1 (#849):** Reuse `test_trip_decision_view_browser.mjs`, `test_site_alternatives_browser.mjs`, `test_event_timeline_bridge_browser.mjs`, and `test_plan_entry_browser.mjs` in the combined end-to-end acceptance run covering all M6 user flows offline at `1366px` and `320px`.

## Reproduction commands

```bash
# 1. JS unit & integration tests
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_trip_decision_view.mjs \
  poc/map/server/avalon/test_site_alternatives.mjs \
  poc/map/server/avalon/test_event_timeline_bridge.mjs \
  poc/map/server/avalon/test_plan_entry.mjs \
  poc/map/server/avalon/test_plan_binding.mjs

# 2. Offline Playwright browser tests (1366px & 320px, live local FastAPI server)
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_trip_decision_view_browser.mjs \
  poc/map/server/avalon/test_site_alternatives_browser.mjs \
  poc/map/server/avalon/test_event_timeline_bridge_browser.mjs \
  poc/map/server/avalon/test_plan_entry_browser.mjs

# 3. Python V4 live decision backend tests
/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest poc.map.server.avalon.test_v4_live_decision

# 4. Whitespace check against base commit
git diff --check b414f1a0a73af824ec0ebd53d82a7252e3ad93da..HEAD
```
