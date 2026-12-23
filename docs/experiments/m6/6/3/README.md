# M6.6.3 · Save a private plan and recheck it

December 23, 2026 · [Issue #848](https://github.com/TusharSariya/advancedWeather/issues/848) · [Parent #823](https://github.com/TusharSariya/advancedWeather/issues/823) · Upstream [#846](https://github.com/TusharSariya/advancedWeather/issues/846), [#847](https://github.com/TusharSariya/advancedWeather/issues/847) · Downstream #850 (M6.7.2) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `b550d16c041355c8ef2771994e252e5efb0a734a` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 external network requests**, **0 provider bytes**.

## Summary

M6.6.3 adds opt-in private local plan persistence, reload/expiry gating, deletion, and immutable revision rechecks to the Avalon Trip view (`variant=C`), wired to `POST /avalon/v4/recompute` ([#846](https://github.com/TusharSariya/advancedWeather/issues/846)) and `window.AvalonTripDecision` ([#847](https://github.com/TusharSariya/advancedWeather/issues/847)):

1. **Default privacy invariant:** Precise GPS and custom origin coordinates remain **session-only by default**. Initial page load and normal browsing write **zero** bytes to `localStorage`, `sessionStorage`, cookies, or IndexedDB. Reloading the page discards any unsaved GPS fix cleanly.
2. **Opt-in redacted local save:** Only when the user explicitly clicks **Save plan locally** (with explicit privacy notice acknowledgement) does the app write a redacted `avalon-saved-plans/v1` envelope under `avalon.m6.savedPlans.v1`, containing redacted `avalon-observing-plan/v1` plan fields, target, constraints, mode, and immutable decision history (`D0`, `D1`, ...). Raw GPS coordinates and forbidden coordinate keys (`lat`, `lon`, `lng`, `latitude`, `longitude`, `coordinates`, `coord`, `coords`, `gps`, `accuracy_m`, `accuracyM`) and raw coordinate pairs are strictly blocked before serialization.
3. **Reopen & expiry gate:** Reopening a saved plan restores its target, constraints, mode, and immutable decision history. If the snapshot is expired, stale, or missing required expiry/decision evidence, active advice is withheld (`requiresRefresh: true`, `adviceWithheld: true`), `window.AvalonTripDecision` is invalidated, departure CTA/itinerary are hidden, and the next useful weather check time is displayed in `America/St_Johns` (with UTC provenance) until an explicit Refresh/Recheck succeeds.
4. **Recheck with immutable revision diff:** Clicking **Refresh / Recheck now** / **Recheck plan** (`home_departure` or `parked_stop` legal parked stop) calls `POST /avalon/v4/recompute` with frozen `D0`, preserves `D0` immutably, appends linked `D1` after verifying `prior_decision_preserved: true`, `parent_decision_id`, and `prior_decision_sha256`, and displays the structured `revision_diff` and next useful check time (`America/St_Johns`).
5. **Complete deletion:** Clicking **Delete saved plan** (or **Clear all saved plans**) immediately removes the entry from storage (deleting the `avalon.m6.savedPlans.v1` key completely when empty) and clears retained in-memory plan history so reload finds zero retained plan data.

## Inputs and dated references

| Input | Kind | Dates / Window (UTC) | Role in M6.6.3 |
|---|---|---|---|
| St. John's (`st-johns`) & Whitbourne (`whitbourne`) public anchors | Synthetic / simulation decision cases | Initial cutoff `2027-01-11T00:00:00Z`, recompute cutoff `2027-01-11T01:15:00Z`, common window `2027-01-11T01:00:00Z`–`2027-01-11T02:00:00Z` | Live `POST /avalon/v4/recompute` browser verification for `parked_stop` `D0 -> D1` immutable chaining and `revision_diff` |
| Expired snapshot gate fixture | Synthetic negative fixture | Saved expiry `2026-12-23T01:00:00Z` (past system clock `2026-12-23T18:40Z`), next check `2027-01-11T02:30:00Z` | Proves reopening an expired saved plan withholds advice, hides departure CTA/itinerary, and shows next check in `America/St_Johns` (`NST`/`NDT`) |
| Mock session GPS fix | Synthetic browser geolocation fixture | Session-only fix timestamp `Date.now()` (synthetic non-private coordinates) | Proves reload discards unsaved GPS fix and opt-in save redacts session origins with `requires_location_reconfirm: true` |
| Corrupt / unknown-version storage fixtures | Synthetic negative fixtures | N/A | Proves corrupt JSON, unknown `schema_version`, duplicate IDs, missing expiry, and broken chains are rejected cleanly with zero silent fallback |

All automated tests run offline against local synthetic inputs and the live local FastAPI server. **No live field observations, raw provider payloads, private coordinates, or calibrated trip-success probability claims are included.**

## Changed files

- [`plan_persistence.mjs`](../../../../../poc/map/server/avalon/plan_persistence.mjs):
  - Pure validation/redaction/expiry/privacy helpers (`assertNoForbiddenData`, `assertNoCoordinateLeak`, `redactPlanForStorage`, `sanitizeDecisionNode`, `evaluateSnapshotExpiry`, `validateSavedPlansEnvelope`, `validateRecomputeResponse`, `resolveRecomputeNextCheck`, `formatUtcToStJohns`).
  - Headless `createPlanPersistenceController` with read-only init (zero writes on load), opt-in save, strict expiry gate on reopen, immutable `D0 -> D1` recompute chaining against `POST /avalon/v4/recompute`, race guard (`AbortController` + monotonic sequence token), complete key removal on delete/clear, and explicit corrupt-storage rejection.
  - Browser `mountPlanPersistence` mounted inside `#plan-persistence-slot` immediately after `#trip-decision-slot` in Trip view (`variant=C`), preserving `#trip-v4-slot` as `article.firstElementChild`, exposing `window.AvalonPlanPersistence`, detecting unsaved GPS fixes from both `window.AvalonPlanBinding` and `window.AvalonSelection`, and syncing expiry/invalidation with `window.AvalonTripDecision`.
- [`plan_persistence.css`](../../../../../poc/map/server/avalon/plan_persistence.css): Dark-theme styling matching `trip_decision_view.css` with responsive `min-width: 0` grid containment and `44px` mobile touch targets.
- [`routes.py`](../../../../../poc/map/server/avalon/routes.py): Additive `GET /plan_persistence.css` and `GET /plan_persistence.mjs` static asset routes under existing `guard(request)` and CSP/`no-store`/`nosniff` headers (`+2` lines).
- [`index.html`](../../../../../poc/map/server/avalon/index.html): Minimal additive stylesheet link, `<div id="plan-persistence-slot"></div>` placed immediately after `#trip-decision-slot`, and `mountPlanPersistence` bootstrap (`+8/-1` lines).
- Tests:
  - [`test_plan_persistence.mjs`](../../../../../poc/map/server/avalon/test_plan_persistence.mjs) (Node unit tests covering privacy, redaction, expiry gate, immutable recompute diff, delete, corrupt storage, schema rejection, HTTP errors, broken chain)
  - [`test_plan_persistence_browser.mjs`](../../../../../poc/map/server/avalon/test_plan_persistence_browser.mjs) (offline Playwright tests hitting live `POST /avalon/v4/recompute` at `1366px` and `320px`)

## Comparison vs. pinned M5 replay

| Aspect | Pinned M5 replay (`#739` / `/avalon/trip-v4`) | M6.6.3 Opt-in private plan & recheck (`#848`) |
|---|---|---|
| Local plan save | None (ephemeral static replay) | Explicit opt-in local save under `avalon.m6.savedPlans.v1` with privacy notice; zero writes on load |
| GPS / custom origin persistence | Not bound to live plan | Session-only by default; reload discards unsaved GPS fix; saved plans redact session origins and prompt re-confirmation on reopen |
| Reopening an expired snapshot | Static expiry notice only | Strict gate withholds advice, invalidates `window.AvalonTripDecision`, hides departure CTA/itinerary, and displays next useful check in `America/St_Johns` |
| Recheck & audit chain | Isolated static recheck | Live `POST /avalon/v4/recompute` (`#846`) chaining immutable `D0 -> D1` with `prior_decision_preserved` badge, SHA-256 link check, and `revision_diff` |
| Delete / retention clearing | N/A | Removes entry and deletes storage key completely when empty; clears retained in-memory history |

The pinned M5 replay (`#739` / `v4_trip.mjs`) was **not** modified and remains intact as `article.firstElementChild` (`#trip-v4-slot`).

## Verification results

All checks ran locally with $0 spend and zero external network requests:

| Command / Suite | Result |
|---|---|
| `/opt/homebrew/bin/node --test poc/map/server/avalon/test_plan_persistence.mjs poc/map/server/avalon/test_trip_decision_view.mjs poc/map/server/avalon/test_site_alternatives.mjs poc/map/server/avalon/test_event_timeline_bridge.mjs poc/map/server/avalon/test_plan_entry.mjs poc/map/server/avalon/test_plan_binding.mjs` | **40 passed, 0 failed** |
| `/opt/homebrew/bin/node --test --test-concurrency=1 poc/map/server/avalon/test_plan_persistence_browser.mjs poc/map/server/avalon/test_trip_decision_view_browser.mjs poc/map/server/avalon/test_site_alternatives_browser.mjs poc/map/server/avalon/test_event_timeline_bridge_browser.mjs poc/map/server/avalon/test_plan_entry_browser.mjs` | **15 passed, 0 failed** (offline Playwright at `1366px` and `320px`; `externalRequests: 0`, `pageErrors: 0`) |
| `/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python -B -m unittest poc.map.server.avalon.test_v4_live_recompute poc.map.server.avalon.test_v4_live_decision` | **27 passed, 0 failed** (`0.201s`) |
| `/opt/homebrew/bin/node --test --test-concurrency=1 poc/map/server/avalon/test_v4_trip_browser.mjs` | **1 skipped** (requires optional fixture env; `#trip-v4-slot` and empty-storage invariants directly verified across all 5 M6 browser tests) |

### Bugs caught and fixed during verification

1. **Missing-expiry fallback check:** `evaluateSnapshotExpiry` initially counted `plan.interval.end_utc` as a snapshot expiry even when `decision_chain` was empty and provider expiry was `null`. Fixed so plans lacking an evaluated decision or explicit snapshot expiry always return `requiresRefresh: true, adviceWithheld: true`.
2. **Mobile containment & pre-existing chip note:** Hardened `.pp-panel` with `grid-template-columns: minmax(0, 1fr)` and `min-width: 0` so `#plan-persistence-panel` has zero overflow at `320px`. Browser audit noted a pre-existing `5px` horizontal overflow from `#plan-entry-views-chip` (`325px > 320px`) inside `plan_entry.css` (left untouched as outside #848 scope).
3. **Past-expiry clock alignment:** Updated `EXPIRED_TS` in `test_plan_persistence_browser.mjs` from `2027-01-10` (future relative to system clock `2026-12-23`) to `2026-12-23T01:00:00Z` so the expiry gate exercises a genuinely expired snapshot.

## Acceptance check mapping

| Acceptance check (#848) | Evidence |
|---|---|
| Reload discards an unsaved GPS fix | Verified in `test_plan_persistence_browser.mjs` (`1366px` & `320px`): mock device fix sets `AvalonSelection.current().origin === "device"` with zero storage writes; after `page.reload()`, `origin === "preset"`, `localStorage` and `sessionStorage` are empty, and URL contains no coordinates. |
| Reopening an expired plan requires refresh before advice | Verified in unit and browser tests: saving a plan with expired snapshot (`2026-12-23T01:00:00Z`), reloading, and clicking **Reopen** renders `#pp-expiry-gate` (`requiresRefresh: true`, `adviceWithheld: true`), hides `#tdv-departure-cta` and `#tdv-itinerary`, prompts to re-confirm session location, and displays next useful check in `America/St_Johns` (`NST`/`NDT`). Clicking **Refresh / Recheck now** hits live `POST /avalon/v4/recompute` and appends linked `D1` with `prior_decision_preserved` and visible `revision_diff`. |
| Deletion clears retained plan data | Verified in unit and browser tests: clicking **Delete saved plan** removes `avalon.m6.savedPlans.v1` from `localStorage` completely (`localStorage.getItem(...) === null`, `Object.keys(localStorage)` empty), clears in-memory history, and reload confirms zero retained plans. |
| Missing/stale input marks unavailable evidence; no silent fixture fallback | Verified for corrupt JSON, unknown `schema_version`, duplicate IDs, missing expiry/decision, missing recompute builder, broken `parent_decision_id` / `prior_decision_preserved`, and HTTP 400 errors. `silent_fallback_permitted: false` enforced throughout. |
| Automated regression checks; distinguish provider output vs simulations; no uncalibrated probability claims | Verified across 40 JS unit + 15 Playwright browser + 27 Python tests. `Simulated` badge shown for simulation evidence; `probability_claim_status: "uncalibrated-withheld"` and regex guard blocks `% chance/probability/likelihood/odds/success`. |

## Limitations and handoff notes

- **Simulated vs. field evidence:** Browser recheck tests execute synthetic `parked_stop` inputs through the real local FastAPI `POST /avalon/v4/recompute` engine. No real-time network downloads or calibrated trip-success probabilities are included in this $0 offline baseline.
- **No default recompute request auto-built on load:** To honor ADR 0002 (zero silent fixture fallback), `window.AvalonPlanPersistence` requires a caller-supplied `setRecheckRequestBuilder(...)` or explicit `requestPayload` to execute live recomputes; otherwise it explicitly surfaces an unavailable message while preserving `D0`.
- **Pre-existing mobile overflow outside scope:** In Trip view at `320px`, pre-existing `#plan-entry-views-chip` (`plan_entry.css`) extends `5px` beyond viewport (`325 > 320`); `#plan-persistence-panel` itself fits strictly within `320px`.
- **Handoff for M6.7.2 (#850):** Reuse `test_plan_persistence.mjs`, `test_plan_persistence_browser.mjs`, and `window.AvalonPlanPersistence` alongside the M6.6.2 decision view and M6.5.5 recompute engine in end-to-end persistence/recheck acceptance and address the pre-existing `5px` `#plan-entry-views-chip` overflow at `320px` if desired.

## Reproduction commands

```bash
# 1. JS unit & integration tests
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_plan_persistence.mjs \
  poc/map/server/avalon/test_trip_decision_view.mjs \
  poc/map/server/avalon/test_site_alternatives.mjs \
  poc/map/server/avalon/test_event_timeline_bridge.mjs \
  poc/map/server/avalon/test_plan_entry.mjs \
  poc/map/server/avalon/test_plan_binding.mjs

# 2. Offline Playwright browser tests (sequential to avoid CPU contention)
/opt/homebrew/bin/node --test --test-concurrency=1 \
  poc/map/server/avalon/test_plan_persistence_browser.mjs \
  poc/map/server/avalon/test_trip_decision_view_browser.mjs \
  poc/map/server/avalon/test_site_alternatives_browser.mjs \
  poc/map/server/avalon/test_event_timeline_bridge_browser.mjs \
  poc/map/server/avalon/test_plan_entry_browser.mjs

# 3. Python V4 recompute & live decision backend tests
/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest \
  poc.map.server.avalon.test_v4_live_recompute \
  poc.map.server.avalon.test_v4_live_decision

# 4. Whitespace check against base commit
git diff --check b550d16c041355c8ef2771994e252e5efb0a734a..HEAD
```
