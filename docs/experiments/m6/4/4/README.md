# M6.4.4 · Display and select feasible alternatives on the map

December 23, 2026 · [Issue #841](https://github.com/TusharSariya/advancedWeather/issues/841) · [Parent #820](https://github.com/TusharSariya/advancedWeather/issues/820) · [Upstream M6.4.2 (#839)](https://github.com/TusharSariya/advancedWeather/issues/839) · [Upstream M6.4.3 (#840)](https://github.com/TusharSariya/advancedWeather/issues/840) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `adc7a02263ee9d636e68e0b60fbcb4b59a1c2d46` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 hosted routing requests**, **0 external network requests**.

## Summary

M6.4.4 implements **Design A · Explain the trip on the map** on the Avalon map via [`site_alternatives.mjs`](../../../../../poc/map/server/avalon/site_alternatives.mjs) and [`site_alternatives.css`](../../../../../poc/map/server/avalon/site_alternatives.css), wired with minimal additive hooks into [`index.html`](../../../../../poc/map/server/avalon/index.html) and [`routes.py`](../../../../../poc/map/server/avalon/routes.py) (keeping hooks cleanly modular ahead of `#843`). It bounds displayed observing-site alternatives while always preserving `home` and any manual/custom pin, renders local OSRM road geometry with **zero straight-line substitutes**, displays `#840` viewing cones (`clear` / `obstructed` / `unknown`), supports single-revision atomic pin switching with the Trip drawer closed, distinguishes inspecting an alternative from accepting the recommended trip, clears the drive line on Stay Home, and immediately removes newly infeasible routes and invalidates selected advice when `return_deadline_utc` or drive caps are tightened.

## Inputs and provenance

| Input / Fixture | Timestamp / Edition | Evidence Mode | Notes |
|---|---|---|---|
| Pinned `#738` OSRM summary ([`reference.json`](../../../m5/693-acquisition/738-routing/reference.json)) | `newfoundland-and-labrador-261201.osm.pbf` · replication `2026-12-01T20:58:13Z` | `retained` (`static_osrm_model`) | Served via explicit opt-in `"Load #738 summary"` button hitting `POST /avalon/sites/shortlist` + `POST /avalon/routes/round-trip`. Built with `overview=false`, so `geometry` is `null` (`unavailable_in_summary_reference`); **0** straight-line polylines are drawn. |
| Negative/default replay timestamps | Cutoff `2026-12-23T21:00:00Z` (`17:30 NST`), departure `2026-12-23T22:00:00Z` (`18:30 NST`), wide deadline `2026-12-24T05:00:00Z` (`01:30 NST`), tight deadline `2026-12-24T00:00:00Z` (`20:30 NST`) | `UTC` joins · `America/St_Johns` display | Matches `#839` and `#840` replay contract. |
| Simulated Design A fixtures ([`test_site_alternatives.mjs`](../../../../../poc/map/server/avalon/test_site_alternatives.mjs), [`test_site_alternatives_browser.mjs`](../../../../../poc/map/server/avalon/test_site_alternatives_browser.mjs)) | Synthetic local polyline points and `#840` sector profiles | `simulation` (`simulated: true`) | Tests positive OSRM polyline rendering across both `map` and `satellite` basemaps, viewing cone sector states, return-time tightening invalidation, redacted/missing geometry gaps, stale/expired graphs, unknown access, and privacy leaks. |

No raw provider payloads, API keys, private coordinates, or personal routes are committed. Only the two verified public town display anchors (`st-johns`, `whitbourne`) from [`event_geometry.py`](../../../../../poc/map/server/avalon/event_geometry.py) (`PUBLIC_SITES`) are built in, and all display anchors stay strictly in browser memory for pixel projection.

## Design A · Map-overlay contract (`avalon-site-alternatives/v1`)

| Requirement | Implementation |
|---|---|
| **Bound candidate count** | `boundAlternatives()` caps displayed sites at `maxAlternatives = 6` by default while **always preserving** `home` and any `custom`/manual pin, recording `omitted_count` and `omitted_site_ids`. |
| **Local OSRM road geometry only** | `extractRoadGeometry()` accepts `outbound.geometry.points` **only** when `route_status === "routed"`, `geometry_status === "available"`, `points.length >= 2` finite `[lon, lat]` pairs, and `straight_line_fallback_used !== true`. Missing, `unavailable_in_summary_reference`, `redacted_private_endpoint`, or invalid geometry draws **0** `<polyline>` elements and displays an explicit gap message. |
| **Basemap legibility (`map` & `satellite`)** | Three-layer halo SVG casing (`#051119` / `#02080d`) + high-contrast stroke (`#69e2c4` recommended, `#ffce81` dashed alternative) with origin/destination endpoint markers and high-contrast dark-backed callout (`distance · one-way duration · ETA America/St_Johns`), keyed on `data-basemap="map" \| "satellite"`. |
| **Viewing cones (`#840`)** | `buildViewingConeSectors()` renders `clear`, `obstructed`, and `unknown` pie-wedge arcs at candidate pins. Missing, stale (`layer_status.terrain.usable !== true`), or datum-mismatched terrain **never** promotes a sector to `clear`. `darknessCannotProveAccess` is fixed to `true`. |
| **Single-revision pin switching** | `selectAlternative()` increments `revision_seq`, computes a deterministic SHA-256 `ui_revision`, and atomically updates route, arrival, limits, viewing cone, and comparison in a single `avalon:alternativeschange` event. |
| **Inspecting vs. recommended** | `inspected_site_id` and `recommended_site_id` are separate state fields with explicit badge text and `"Accept this trip"` / `"Back to recommended"` controls. Accepting an `excluded`, `unavailable`, or `unknown`-access site is blocked. |
| **Stay home clears drive line** | `selectHome()` clears `routeLayer` (**0** `<polyline>` elements) and sets `is_home_active: true`, `has_drive_line: false`, while preserving `recommended_site_id`. |
| **Drawer-closed pins & keyboard list** | Accessible `<button class="alt-pin">` markers mount directly on `#geo` independent of the Trip drawer (`article`). The collapsible `#site-alternatives-panel` groups sites (`Feasible & home baseline`, `Unresolved`, `Excluded`, `Unavailable`) and supports `ArrowDown`/`ArrowUp`/`Home`/`End`/`Enter`/`Space`/`Escape` without hijacking Map/Compare/Trip tab shortcuts. |
| **Return-time & cap invalidation** | `tightenConstraints()` re-evaluates legs immediately against `returnDeadlineUtc`, `maxOutboundDriveSeconds`, `maxReturnDriveSeconds`, and `maxRoundTripDriveSeconds`. Newly infeasible routes move to `excluded` with exact reasons (`return_deadline_exceeded`, `outbound_drive_cap_exceeded`, etc.), their drive lines are removed, `recommended_site_id` is cleared (`advice_status: "invalidated"`), `ObservingPlanStore` invalidates `map`, `compare`, and `trip` views, and **`home` remains visible and selectable** when `no_feasible_drive === true`. |
| **ADR 0002 & privacy invariants** | `silent_fallback_permitted: false`, `probability_claim_status: "uncalibrated-withheld"`, zero browser storage writes, zero forbidden coordinate keys in serialized state (`assertNoForbiddenCoordKeys`), and explicit rejection of private coordinate leaks into DOM/URL/state. |

### Minimal hooks for `#843` compatibility

- [`routes.py`](../../../../../poc/map/server/avalon/routes.py): +2 lines serving `/site_alternatives.css` and `/site_alternatives.mjs` with `Cache-Control: no-store`.
- [`index.html`](../../../../../poc/map/server/avalon/index.html): `<link rel="stylesheet" href="/site_alternatives.css">`, one `avalon:mappaint` event dispatch at the end of `paint()`, and `mountSiteAlternatives(...)` exposing `window.AvalonSiteAlternatives`.

## Return-time invalidation & no-straight-line verification

1. **Tightening return time (`2026-12-24T05:00:00Z` → `2026-12-24T00:00:00Z`):**
   - Before tightening: `whitbourne` recommended & inspected (`routed`, `89.8 km · 1h 10m one-way`, OSRM polyline drawn, `no_feasible_drive: false`).
   - After tightening: `whitbourne` transitions to `excluded` (`return_deadline_exceeded`), active road polyline count drops to **0**, `recommended_site_id` becomes `null`, `advice_status` becomes `"invalidated"`, `no_feasible_drive` becomes `true`, `home` stays visible (`preserved_home: true`), and `ObservingPlanStore` invalidates `map`, `compare`, and `trip`.
2. **No-straight-line verification:**
   - Real `#738` summary replay (`overview=false`, `geometry_status: "unavailable_in_summary_reference"`) draws **0** `<polyline>` elements and displays `unavailable_in_summary_reference — no straight-line substitute`.
   - `redacted_private_endpoint`, single-point arrays, non-finite coordinates, and `straight_line_fallback_used: true` all draw **0** `<polyline>` elements.

## Comparison vs. pinned M5 replay

| Aspect | Pinned M5 (`#738` / `#717` / `index.html`) | M6.4.4 Design A Site Alternatives (`#841`) |
|---|---|---|
| Map markers | 2 static town pins (`stjohns`, `whitbourne`) + single custom pin | Bounded candidate set (default max 6) preserving `home` + manual/custom pin, drawer-independent |
| Road geometry | None rendered on map | Local OSRM road polyline with 3-layer halo over both basemaps; **0** straight-line substitutes |
| Viewing cones | None on map | `#840` clear / obstructed / unknown bearing wedges; darkness never proves access |
| Selection semantics | Single map pin drives weather readout | Distinct `inspected_site_id` vs `recommended_site_id`; atomic single-revision switching |
| Deadline tightening | Static replay in Trip drawer only | Immediate exclusion + advice & `ObservingPlanStore` view invalidation; `home` stays visible |
| Unrequested requests on load | 0 | 0 (`#738` summary replay is explicit opt-in via button) |

## Verification results

All checks ran locally offline with $0 spend:

| Command / Suite | Result |
|---|---|
| `node --test poc/map/server/avalon/test_site_alternatives.mjs` (7 tests) | **7 / 7 passed** (110.6 ms) |
| `node --test poc/map/server/avalon/test_observing_plan.mjs test_plan_binding.mjs test_plan_entry.mjs` (23 tests) | **23 / 23 passed** (baseline unchanged) |
| `node --test poc/map/server/avalon/test_site_alternatives_browser.mjs` (Playwright, `1366x826` & `320x680`) | **3 / 3 passed** (9.68 s) |
| `node --test poc/map/server/avalon/test_plan_entry_browser.mjs` (Playwright, `1366x826` & `320x680`) | **3 / 3 passed** (12.91 s) |
| Python `unittest`: `test_local_routing`, `test_site_shortlist`, `test_site_viewing_direction`, `test_observing_plan`, `test_point_inspector_routes` | **49 / 49 passed** (0.215 s) |

### Browser checks caught and fixed during implementation

1. Initial `"Load #738 summary"` button payload used `include_public_catalogue` / `extra_candidates` instead of `site_shortlist.py`'s `use_catalogue` / `sites` — fixed and verified live against `POST /avalon/sites/shortlist` + `POST /avalon/routes/round-trip`.
2. At `320x680` mobile viewport, `.alt-dock` initially sat behind `.avalon-timeline-controls` (`−1h` button) — moved to `position: fixed` above `var(--avalon-clock-height)` + `var(--avalon-credit-offset)` with `z-index: 35` and verified clickable on both `1366px` and `320px`.

## Limitations and handoff for M6.6.2 (`#847`)

- **No OSRM polyline in `#738` summary:** The committed `#738` reference JSON used `overview=false`; live polyline rendering on retained data requires a local OSRM export with `overview=full` / `geometry.points` for public endpoints (never fabricated client-side).
- **Private endpoints remain redacted:** Custom/home endpoints omit road geometry (`redacted_private_endpoint`) by design.
- **No fabricated park coordinates:** Public site pins other than `st-johns` and `whitbourne` require an explicit in-memory display anchor supplied by the caller/catalogue before rendering on canvas.
- **Handoff interface for `#847`:** `window.AvalonSiteAlternatives` exposes `loadDataset({routing, viewingDirection, shortlist, manualSiteId, recommendedSiteId, inspectedSiteId, displayAnchors})`, `selectAlternative(siteId)`, `selectHome()`, `acceptInspectedSite()`, `tightenConstraints({...})`, `setDisplayAnchor(siteId, [lon, lat])`, `getState()`, and emits `avalon:alternativeschange` on `document` with every atomic revision snapshot.

## Reproduction commands

```bash
# JS unit suites (offline)
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_site_alternatives.mjs \
  poc/map/server/avalon/test_observing_plan.mjs \
  poc/map/server/avalon/test_plan_binding.mjs \
  poc/map/server/avalon/test_plan_entry.mjs

# Playwright offline browser regression suites (1366px & 320px)
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_site_alternatives_browser.mjs \
  poc/map/server/avalon/test_plan_entry_browser.mjs

# Python upstream & route contract tests
PYTHONPATH=poc/map/server:. \
  /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python -B -m unittest \
  poc.map.server.avalon.test_local_routing \
  poc.map.server.avalon.test_site_shortlist \
  poc.map.server.avalon.test_site_viewing_direction \
  poc.map.server.avalon.test_observing_plan \
  poc.map.server.avalon.test_point_inspector_routes
```
