# M6.1.2 · Build the Plan an observation entry point

December 23, 2026 · [Issue #825](https://github.com/TusharSariya/advancedWeather/issues/825) · [Parent #817](https://github.com/TusharSariya/advancedWeather/issues/817) · [Upstream #822](https://github.com/TusharSariya/advancedWeather/issues/822) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `8414b3aa40731499f852c19f50dca98ae1ba9e5f` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.1.2 adds the `"Plan an observation"` entry point to the existing Avalon map app using the versioned `avalon-observing-plan/v1` contract from [M6.1.1](../1/README.md). Users can search, filter by observing category, pick a date range and decision cutoff (joined on UTC, displayed in `America/St_Johns`), choose observer mode (`visual`, `camera`, `telescope`) and timing mode (`continuous`, `scheduled`), and explicitly distinguish `upcoming`, `tonight`, `custom`, and opt-in `pinned-replay` (`#739`). Selecting a second target immediately cancels the first request via `AbortController` and discards any out-of-order late response via a monotonic request sequence token plus revision check. Changing target, time, mode, or plan kind immediately invalidates previous decisions across Map, Compare, and Trip.

## Inputs and dated references

| Input | Kind | Dates / Window (UTC) | Role in M6.1.2 |
|---|---|---|---|
| St. John's & Whitbourne anchors (`st-johns`, `whitbourne`) | Public synthetic town anchors (`event_geometry.PUBLIC_SITES`) | `2026-12-23T21:00:00Z` | Negative cases (missing provider receipt, late receipt exclusion, no silent fallback) and explicit `#739` pinned-replay selection |
| Bundled Horizons `jupiter` reference (`event_geometry.JANUARY`) | Computed reference (`simulation`, `expires_utc: null`) | `2027-01-10T01:30:00Z` to `2027-01-10T02:00:00Z` (cutoff `00:00Z`) | Positive upcoming-event-date target; explicitly surfaced as `stale` (`missing_expires`) rather than promoted to live/ready provider evidence |
| Bundled Horizons `moon` reference (`event_geometry.DECEMBER`) | Retained computed reference (`retained`, expires `2026-12-29T18:11:12Z`) | `2026-12-23T00:00:00Z` to `2026-12-23T03:00:00Z` (cutoff `2026-12-22T23:30:00Z`) | Positive `tonight` / `moon-dark-sky` target inside expiry window; tested expired at `2026-12-31T00:00:00Z` |
| Explicit `#739` pinned WeatherNext 3 replay (`wn3-360-lead-pin`) | Retained provider cache (opt-in only) | Init `2026-12-22T18:00:00Z`; receipt `2026-12-23T03:36:28.113539Z`; expires `2026-12-30T03:22:10Z` | Isolated under `plan_kind: "pinned-replay"` behind an unchecked-by-default explicit opt-in checkbox; verified M5 baseline parity |
| Dated catalogue fixtures (`event_catalogue.py` `#709`, `#711`, `#712`) | Synthetic fixtures (`simulation`) | Dec 2026 – Jan 2027 windows | Cover eclipses, meteor showers (`radiant`), deep sky (`field`), comet, occultation, illuminated pass, and retained aurora reference |
| Missing-provider negative fixture (`missing-provider-check`) | Explicit `unknown` (`evidence_kind: "unknown"`) | `2026-12-23T21:00:00Z` to `2026-12-23T23:00:00Z` | Proves missing edition/receipt/expiry stays `unavailable` across Map, Compare, and Trip with zero silent fallback |
| DST transition inputs (`America/St_Johns`) | Synthetic wall-time fixtures | Fall-back `2026-11-01T01:30:00`; spring-forward `2026-03-08T02:30:00` | Verified rejected explicitly (`ambiguous_dst_instant` / `nonexistent_dst_instant`) before any request is sent |

No raw provider payloads, private coordinates, personal routes, or uncalibrated probability claims are included in the UI, URLs, logs, browser storage, or version control.

## Changed modules and integration

- [`plan_entry.mjs`](../../../../../poc/map/server/avalon/plan_entry.mjs): Catalogue metadata, `filterTargets`, `buildRawPlanFromEntry`, headless `createPlanController` (wrapping `createObservingPlanStore()` with `AbortController` + monotonic `requestSeq` + server revision guard), and `mountPlanEntry` using a native modal `<dialog>`.
- [`plan_entry.css`](../../../../../poc/map/server/avalon/plan_entry.css): Responsive layout for 1366 px desktop and 320 px mobile viewports; preserves focus-mode hiding and avoids covering `Layers`, `Zoom`, or `<header>`.
- [`routes.py`](../../../../../poc/map/server/avalon/routes.py): Additive asset routes `GET /plan_entry.mjs` and `GET /plan_entry.css` behind `guard(request)` and existing CSP/`no-store`/`nosniff` headers.
- [`index.html`](../../../../../poc/map/server/avalon/index.html): Minimal additive stylesheet link and module mount exposing `window.AvalonPlan`, dispatching `avalon:directioninvalidate` on plan invalidation, and preserving:
  - all 5 existing `<header> > a` links inside `.avalon-more` (`overlay/shell.js`),
  - `#trip-v4-slot` as `article.firstElementChild` in Trip view,
  - zero new `localStorage` / `sessionStorage` / cookie / IndexedDB / Cache Storage writes,
  - zero unrequested network requests on initial page load.
- Tests:
  - [`test_plan_entry.mjs`](../../../../../poc/map/server/avalon/test_plan_entry.mjs) (Node unit/integration + out-of-order race test)
  - [`test_plan_entry_browser.mjs`](../../../../../poc/map/server/avalon/test_plan_entry_browser.mjs) (offline Playwright browser tests at 1366 px and 320 px, including real browser out-of-order `fetch` race)

## Comparison vs. pinned M5 replay (`#739`)

Verified locally against [`docs/experiments/m5/v4/replay/README.md`](../../../m5/v4/replay/README.md) with `poc.map.server.avalon.v4_replay --require-retained`:

- **M5 baseline result (unchanged):** 1,024 native WeatherNext 3 values, 116/128 St. John's and 106/128 Whitbourne eligible town-hours, 36/64 paired members, 0 values at initialization (`late_parent`), 0 values for missing revision (`revision_not_indexed`), `eventMissingMass = 1`, opening unknown margin `[-1.08, 0.92]`, conditional margin `[0.12, 0.52]`, tie weight `0.54`, sampling allowance `0.13239375566353537`, cold `445.36 ms`, warm `252.55–257.48 ms`, peak RSS `106,758,144` bytes, `immutableStores = 1`, `blockedNetworkAttempts = 0`, `providerRequests = 0`, `providerBytes = 0`.
- **Behavioral changes in M6.1.2:**

| Aspect | Pinned M5 replay (`#739`) | M6.1.2 Plan an observation entry point (`#825`) |
|---|---|---|
| Entry & plan kinds | Hardcoded replay only; no unified search/category/date-range/plan-kind picker | Dedicated `"Plan an observation"` modal with search, all 7 observing categories, UTC/local date range & cutoff, observer mode (`visual`/`camera`/`telescope`), timing mode (`continuous`/`scheduled`), and explicit `upcoming`, `tonight`, `custom`, and `pinned-replay` options |
| `#739` replay isolation | Always loaded silently by Trip | Excluded from `upcoming`, `tonight`, and `custom` filters; requires `plan_kind: "pinned-replay"` **and** explicit opt-in checkbox (`explicit_selection: true`) |
| Out-of-order request guard | No shared plan revision or request cancellation guard across target switches | `AbortController` cancels prior in-flight validation immediately; monotonic `requestSeq` + `revision` guard discards late responses even when a transport ignores `AbortSignal` |
| Cross-view invalidation | Changing target/time in one view did not invalidate others | Committing a target, time, mode, or plan-kind change immediately clears bound decisions across `map`, `compare`, and `trip`, emits `avalon:planinvalidated`, and dispatches `avalon:directioninvalidate` |
| Missing/stale/expired inputs | Handled per-endpoint | Explicitly surfaced as `unavailable`, `stale` (`missing_expires`), or `expired` (`snapshot_expired`) with `silent_fallback_permitted: false` and `probability_claim_status: "uncalibrated-withheld"` |
| Persistence & load budget | `avalon.trip.v4.settings` only | Plan entry state is session-memory only: zero browser storage keys added and zero unrequested validation calls on initial load |

## Acceptance check mapping

| Check from #825 | Evidence |
|---|---|
| Selecting a second target cancels the first result even if its response arrives last | `test_plan_entry.mjs` (`CRITICAL: out-of-order response race...`) starts target A (`moon`), selects target B (`jupiter` `#739` replay), asserts target A's `AbortSignal` fires immediately, deliberately ignores abort and resolves B first then A last, and proves A returns `{ok: false, ignored: true, reason: "superseded_response"}` while B's revision and all 3 view decisions (`map`, `compare`, `trip`) remain intact. Verified in-browser at 1366 px in `test_plan_entry_browser.mjs`. |
| Missing or stale input explicitly marked unavailable; prevent silent fixture fallback | Tested in both Node and browser tests: `missing-provider-check` (`evidence_kind: "unknown"`), `jupiter-jan-2027` (`missing_expires` → `stale`), expired `moon-dark-sky-dec-2026` at `2026-12-31T00:00:00Z` (`snapshot_expired` → `expired`), late-receipt exclusion at `2026-12-23T21:00:00Z` (`no_eligible_receipts`), and offline transport failure (`validation_transport_unavailable`). In all cases `replay_ref` stays `null` (never falls back to `#739`) and `silent_fallback_permitted` stays `false`. |
| Automated regression checks; distinguish provider output from simulations; no uncalibrated probability claims | Catalogue badges and payloads explicitly separate `retained`, `simulation`, and `unknown` evidence; `probability_claim_status` is enforced as `"uncalibrated-withheld"` via `observing_plan.mjs`. Automated Node, Python, and Playwright tests all pass. |

## Verification results

All tests ran locally with zero outbound network requests and $0 spend:

| Command / Suite | Result |
|---|---|
| `node --test poc/map/server/avalon/test_plan_entry.mjs test_observing_plan.mjs test_v4_settings.mjs test_trip_options.mjs test_point_selection.mjs` | **25 passed, 0 failed, 1 skipped** (opt-in `DIRECTION_REPLAY=1`), including Python ↔ JS SHA-256 parity |
| Python unit tests (`test_observing_plan`, `test_event_catalogue`, `test_event_geometry`, `test_recheck_history`, `test_timeline_index`, `test_observing_methods`) | **43 / 43 passed** (0.116 s) |
| `node --test poc/map/server/avalon/test_plan_entry_browser.mjs` (1366 px & 320 px, offline) | **3 / 3 passed** (11.4 s), 0 external requests, 0 page errors |
| `node --test poc/map/server/avalon/test_v4_settings_browser.mjs` | **3 / 3 passed** (2.1 s) |
| `poc.map.server.avalon.v4_replay --require-retained` (offline `uv`) | **Exit 0**, `immutableStores: 1`, `blockedNetworkAttempts: 0`, `providerRequests: 0`, `providerBytes: 0` |
| `test_v4_trip_browser.mjs` (offline `uv` server, `AVALON_CHECK_RETAINED=1`, 1366 px & 320 px) | **3 / 3 passed** (17.4 s), `externalRequests: 0`, `localStorage` strictly `["avalon.trip.v4.settings"]`, `article.firstElementChild.id === "trip-v4-slot"` preserved |

## Limitations and evidence boundaries

- **No live provider collection or calibrated probabilities:** All new catalogue entries reference retained local bundles, computed Horizons references, or synthetic `#709`/`#711`/`#712` fixtures. None establish live forecast skill or calibrated trip-success probabilities.
- **Downstream view re-execution is deferred:** M6.1.2 owns the entry point, cancellation/staleness guard, and invalidation broadcast (`avalon:planinvalidated` + `window.AvalonPlan`). Full end-to-end re-binding of live Map, Compare, and Trip engines to the shared plan revision is tracked by downstream M6 tasks (including M6.1.3 and M6.6.1).
- **Environment note:** The M4 Python venv (`/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python`) lacks `numpy`, so `/avalon/trip-v4` and `v4_replay` require the offline `uv run --offline --with ...` command from the M5 replay report. The new `plan_entry` modules and `/avalon/observing-plan/*` routes require only Python stdlib + FastAPI.

## Handoff notes for M6.6.1 (#843)

- Consume `window.AvalonPlan` (or `mountPlanEntry` / `createPlanController` from `/plan_entry.mjs`) directly rather than duplicating target/time state.
- Subscribe to `avalon:planinvalidated` / `avalon:planchange` (or `window.AvalonPlan.subscribe`) and verify every displayed Map, Compare, or Trip decision via `checkViewBinding(view, {decisionRevision, decisionId})` before rendering.
- Bind new results with `bindViewDecision(view, {revision, decisionId, payload})` only when `revision === window.AvalonPlan.current().revision` and `evidence_state.status` is `ready` or `partial`.
- Keep `#739` pinned replay behind the explicit opt-in path and continue surfacing `stale`/`expired`/`unavailable` states without fallback.

## Reproduction commands

Run from the repository root (or `/Users/tusharsariya/Projects/advancedWeather-825-m6`):

```sh
# 1. JS/ESM unit & race-condition tests (plus M6.1.1 & M5 regressions)
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_plan_entry.mjs \
  poc/map/server/avalon/test_observing_plan.mjs \
  poc/map/server/avalon/test_v4_settings.mjs \
  poc/map/server/avalon/test_trip_options.mjs \
  poc/map/server/avalon/test_point_selection.mjs

# 2. Python contract, route, and catalogue tests
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest \
  poc.map.server.avalon.test_observing_plan \
  poc.map.server.avalon.test_event_catalogue \
  poc.map.server.avalon.test_event_geometry \
  poc.map.server.avalon.test_recheck_history \
  poc.map.server.avalon.test_timeline_index \
  poc.map.server.avalon.test_observing_methods -v

# 3. Offline Playwright browser test (1366px and 320px, including out-of-order race)
/opt/homebrew/bin/node --test poc/map/server/avalon/test_plan_entry_browser.mjs

# 4. Existing v4 settings browser test
PLAYWRIGHT_MODULE=/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/web/node_modules/playwright-core/index.mjs \
CHROMIUM_EXECUTABLE="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
/opt/homebrew/bin/node --test poc/map/server/avalon/test_v4_settings_browser.mjs

# 5. Pinned M5 replay verifier (offline uv)
PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.avalon.v4_replay --require-retained
```
