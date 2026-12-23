# M6.4 · Combined integration verification (Epic #820)

December 23, 2026 · [Epic #820](https://github.com/TusharSariya/advancedWeather/issues/820) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `16c641a44422fb76d164e1d7fab17b99d8ba05f9` (`origin/master`).
Cost: **$0 spend**, offline/local execution only, **0 hosted routing requests**, **0 external network requests**, **0 provider bytes**.

## Summary

All four merged M6.4 modules chain cleanly end-to-end inside the existing Avalon app over real loopback-guarded HTTP endpoints (`POST /avalon/sites/shortlist` → `POST /avalon/routes/round-trip` → `POST /avalon/sites/viewing-direction` → `site_alternatives.mjs` Design A map overlay) across desktop (`1366×826`) and mobile (`320×680`) viewports and both `map` and `satellite` basemaps.

Provider/retained evidence and simulations remain strictly separated per [ADR 0001](../../../decisions/0001-forecast-availability.md) and [ADR 0002](../../../decisions/0002-provider-fidelity.md). Repeating the full pipeline with expired access, road-graph, and terrain sources suppresses every away-site recommendation (`eligible: []`, `graph_status: "expired"`, `layer_status.terrain.usable: false`, `clear_intervals: []`, `recommended_site_id: null`, **0** `<polyline>` elements, `home` still visible) — **no stale recommendation survives**.

## Integrated modules (all merged on `origin/master`)

| Child | Issue | Module / Endpoint | Role in pipeline | Report |
|---|---|---|---|---|
| M6.4.1 | [#836](https://github.com/TusharSariya/advancedWeather/issues/836) | [`site_shortlist.py`](../../../../poc/map/server/avalon/site_shortlist.py) · `POST /avalon/sites/shortlist` | Access-checked site shortlist (`home`, manual `custom`, `public`), transitive dedup, cutoff freeze | [`m6/4/1/README.md`](1/README.md) |
| M6.4.2 | [#839](https://github.com/TusharSariya/advancedWeather/issues/839) | [`local_routing.py`](../../../../poc/map/server/avalon/local_routing.py) · `POST /avalon/routes/round-trip` | Directed local OSRM round-trip legs, drive caps, deadlines, zero straight-line fallback | [`m6/4/2/README.md`](2/README.md) |
| M6.4.3 | [#840](https://github.com/Tusharsariya/advancedWeather/issues/840) | [`site_viewing_direction.py`](../../../../poc/map/server/avalon/site_viewing_direction.py) · `POST /avalon/sites/viewing-direction` | Per-site terrain, building, and directional lighting segments & sector profiles | [`m6/4/3/README.md`](3/README.md) |
| M6.4.4 | [#841](https://github.com/TusharSariya/advancedWeather/issues/841) | [`site_alternatives.mjs`](../../../../poc/map/server/avalon/site_alternatives.mjs) · Design A overlay | Bounded pins, OSRM polylines, viewing cones, atomic switching, deadline invalidation | [`m6/4/4/README.md`](4/README.md) |

Combined integration test suite: [`poc/map/server/avalon/test_m6_epic4_integration.mjs`](../../../../poc/map/server/avalon/test_m6_epic4_integration.mjs).

## Inputs and evidence separation

| Input | `evidence_mode` / `evidence_kind` | Source / Provenance | Dates (UTC / `America/St_Johns`) |
|---|---|---|---|
| Public town anchors & `#738` OSRM summary (`st-johns` ↔ `whitbourne`) | `retained` (`static_osrm_model`) | [`reference.json`](../../m5/693-acquisition/738-routing/reference.json) (`newfoundland-and-labrador-261201.osm.pbf`, replication `2026-12-01T20:58:13Z`, `ODbL 1.0`, `overview=false`) | Cutoff `2026-12-23T21:00:00Z` (`17:30 NST`), departure `23:00:00Z` (`19:30 NST`), deadline `2026-12-24T05:00:00Z` (`01:30 NST`) |
| Integrated M6.4 scenario (`home`, `custom-pin-sim`, `whitbourne`, `closed-at-arrival` + alias dup, `unknown-dark-park`, `distant-125m`, `unmapped-park`) | `simulation` (`simulated: true`) | Synthetic fixtures inside `test_m6_epic4_integration.mjs` (simulated 6-component access, `avalon-osrm-graph/v1` edges with public polylines, synthetic HRDEM `CGVD2013` terrain, synthetic VIIRS dark sky) | Cutoff `2026-12-23T21:00:00Z` (`17:30 NST`), arrival `22:00:00Z` (`18:30 NST`), pack-up end `23:30:00Z` (`20:00 NST`), exit `23:35:00Z` (`20:05 NST`), wide deadline `2026-12-24T05:00:00Z` (`01:30 NST`), tight deadline `2026-12-24T00:00:00Z` (`20:30 NST`), ultra-tight deadline `2026-12-23T23:30:00Z` (`20:00 NST`) |
| Expired-source replay | `simulation` (evaluated at `as_of_utc`) | Same scenario re-evaluated past access, graph, and terrain expiry | `as_of_utc: 2027-02-15T00:00:00Z` |
| Pinned M5 baseline | `retained` + fixed fixture | Live `GET /avalon/reachability` (`avalon-reachability/v1`) | Fixed `#738` + `simulated-access.json` |

No raw provider payloads, API keys, private coordinates, or personal routes are committed. Only synthetic secret coordinates (`SECRET_CUSTOM_COORD`) are injected in memory to verify non-leakage across HTTP responses, controller state, DOM, URL, and `localStorage`.

## End-to-end integrated trace

From `node --test poc/map/server/avalon/test_m6_epic4_integration.mjs`:

```json
{
  "m6_epic4_pipeline": "PASS",
  "shortlist_buckets": {
    "eligible": 5,
    "excluded": 1,
    "unresolved": 1,
    "dedup_merges": 2,
    "late_excluded": 1
  },
  "whitbourne_viewing_segments": [
    {"status": "clear", "cause": null, "start_utc": "2026-12-23T22:00:00Z", "end_utc": "2026-12-23T22:24:00Z", "duration_seconds": 1440},
    {"status": "obstructed", "cause": "terrain_ridge", "start_utc": "2026-12-23T22:24:00Z", "end_utc": "2026-12-23T22:42:00Z", "duration_seconds": 1080},
    {"status": "clear", "cause": null, "start_utc": "2026-12-23T22:42:00Z", "end_utc": "2026-12-23T23:00:00Z", "duration_seconds": 1080}
  ],
  "tightened_advice_status": "invalidated",
  "expired_graph_status": "expired",
  "expired_eligible_count": 0,
  "retained_738_whitbourne_s": [4179.7, 4112.2],
  "m5_leg_count": 2
}
```

## Integration checks verified

| Epic / ADR check | Result |
|---|---|
| Full HTTP chain `POST /avalon/sites/shortlist` → `POST /avalon/routes/round-trip` → `POST /avalon/sites/viewing-direction` → `site_alternatives.mjs` (`Cache-Control: no-store`, `probability_claim_status: "uncalibrated-withheld"`, `silent_fallback_permitted: false`) | **PASS** |
| Nearby site closed at arrival (`closed-at-arrival`: `08:00–18:00 NST` vs `18:30 NST` arrival) excluded (`closed_at_arrival`); alias duplicate (`closed-park-dup`) merged via `deduplication_log` without masking closure | **PASS** |
| Late closure (`whit-late-closure`, received `21:01Z` > `21:00Z` cutoff) excluded into `late_records_excluded` | **PASS** |
| Unknown access (`unknown-dark-park`) stays `unresolved` / `unknown` and is **never promoted**, even with a valid road edge and `radiance: 0.0` dark sky | **PASS** |
| 125-min trip (`distant-125m`: `65m` out + `60m` return) fails 90-min round-trip cap (`excluded`, `drive_cap_exceeded`, `round_trip_drive_cap_exceeded`) | **PASS** |
| Missing graph coverage (`unmapped-park`) returns `unavailable`, `duration_seconds: null`, `straight_line_fallback_used: false`, `missing_road_graph_coverage` — **zero straight-line fallback** | **PASS** |
| Manual private pin (`custom-pin-sim`) preserved by `boundAlternatives`, outbound geometry redacted (`redacted_private_endpoint`), zero forbidden coordinate keys, zero leaks in API/state/DOM/URL/`localStorage` | **PASS** |
| Ridge (`88°..94°`, `18° ± 0.5°`) on `whitbourne` removes **only** the obstructed sub-interval (`22:24Z..22:42Z`, `1080 s`, `terrain_ridge`), leaving `2520 s` clear and preserving `sector_width_deg: 2.0` | **PASS** |
| Missing terrain (`custom-pin-sim`) stays `overall_status: "unknown"`, `layer_status.terrain.usable: false`, `clear_intervals: []`, zero `clear` viewing-cone sectors | **PASS** |
| Darkness never proves access: `unknown-dark-park` and `closed-at-arrival` return `overall_status: "clear"` with `glare_class: "dark"` while leaving `access_status` (`unknown` / `closed`), `access_disposition` (`unresolved` / `excluded`), and `darkness_cannot_prove_access: true` unchanged | **PASS** |
| Design A browser integration on `/avalon` at `1366×826` and `320×680`: OSRM polyline rendered on both `map` and `satellite` basemaps (`data-straight-line="false"`), viewing cone wedges (`clear` + `obstructed`), 0 `<polyline>` for redacted/unmapped sites, single-revision atomic pin switching keeps `inspected_site_id` distinct from `recommended_site_id`, Stay home clears drive line | **PASS** |
| Tightening return deadline (`2026-12-24T05:00Z` → `00:00Z` triggers `insufficient_observing_time`; `→ 2026-12-23T23:30Z` triggers `return_deadline_exceeded`): removes infeasible routes, sets `recommended_site_id: null` and `advice_status: "invalidated"`, drops `<polyline>` count to **0**, keeps `home` visible and routed | **PASS** |
| Expired-source replay (`as_of_utc: 2027-02-15T00:00:00Z`): `eligible: []`, `graph_status: "expired"`, all away routes `unavailable` with `duration_seconds: null` and `straight_line_fallback_used: false`, `layer_status.terrain.usable: false`, `clear_intervals: []`, `recommended_site_id: null`, `has_drive_line: false`, 0 `clear` cone sectors, `home` preserved — **no stale recommendation survives** | **PASS** |
| Privacy & network hygiene in browser: zero external requests, zero page errors, `sessionStorage` and cookies empty, `site_alternatives.mjs` writes zero `localStorage` keys (only existing `.avalon-layers-toggle` writes `avalon.panels.v1`, verified free of secret coordinates) | **PASS** |

## Comparison vs. pinned M5 replay (`GET /avalon/reachability` / `#738`)

| Aspect | Pinned M5 (`GET /avalon/reachability`, `avalon-reachability/v1`) | M6.4 integrated (`retained` `#738` + `simulation` pipeline) | Effect |
|---|---|---|---|
| Site shortlist & access | Fixed `stjohns`/`whitbourne` pair + static `simulated-access.json` (`synthetic-candidate`) | 6 dated public records + `home` baseline + `custom` pins; `retained` catalogue yields `eligible: []` (0 unverified nighttime permissions) | Prevents static fixtures from masquerading as verified access |
| `#738` directed road legs | `stjohns` → `whitbourne` `4179.7 s` / `89819.2 m`, return `4112.2 s` / `88619.2 m` | Exact parity: `4179.7 s` / `89819.2 m` outbound, `4112.2 s` / `88619.2 m` return | Preserves verified OSRM asymmetry |
| Missing polyline (`overview=false`) | No map geometry rendered | Explicit `geometry: null` (`unavailable_in_summary_reference`), `straight_line_fallback_used: false`, **0** `<polyline>` | Zero fabricated straight-line substitutes |
| Expired source handling | Static fixture served unchanged | Access → `unresolved`, graph → `expired`, terrain → `unknown`, UI → `recommended_site_id: null` (`invalidated`) | No stale recommendation survives |
| Directional sky & viewing cones | Absent from reachability endpoint | Exact UTC + `America/St_Johns` segment splits + Design A viewing cones separated from access status | Ridge removes only obstructed intervals; darkness never proves access |

## Verification results

All suites ran locally offline at **$0 spend** against `16c641a` (plus net-new `test_m6_epic4_integration.mjs`):

| Command / Suite | Result |
|---|---|
| `poc.map.server.avalon.test_site_shortlist` (12) + `test_local_routing` (12) + `test_site_viewing_direction` (11) | **35 / 35 passed** (0.127 s) |
| `test_m6_epic4_integration.mjs` (4 tests incl. `1366px` & `320px` Playwright) + `test_site_alternatives.mjs` (7) + `test_site_alternatives_browser.mjs` (3) | **14 / 14 passed** (9.97 s) |

*(Note: one pre-existing FastAPI/Python 3.14 `DeprecationWarning` for `asyncio.iscoroutinefunction` was observed in `test_site_shortlist`; zero warnings or errors originated in `test_m6_epic4_integration.mjs`.)*

## Unresolved risks, limitations, and decisions (ADR 0002)

1. **`sector_profile` elevation threshold heuristic in `site_alternatives.mjs`:** Real `POST /avalon/sites/viewing-direction` output populates `segments[]` with exact track-relative `status` (`clear` / `obstructed` / `unknown`), while `sector_profile[]` omits a pre-computed `status` field. `buildViewingConeSectors()` falls back to `effective_upper_deg > 15` when `sec.status` is absent, which correctly flags the `18.5°` ridge tested here as `obstructed` but could render a `14°` obstruction as `clear` for a `10°` target. Follow-up UI refinement should pass track-specific `status` or compare against the active target altitude. *(Reported here without modifying merged child modules.)*
2. **Outer lighting-only sectors in `sector_profile`:** When lighting covers `0°..360°` while terrain covers only `80°..100°`, `site_viewing_direction.py` emits the uncovered outer lighting sectors with `terrain_covered: false`. `site_alternatives.mjs` correctly keeps them `unknown` (never promoted to `clear`).
3. **Summary `#738` reference lacks road polylines:** `reference.json` was generated with `overview=false&steps=false` and covers only `st-johns` ↔ `whitbourne`. Retained map polylines require a local OSRM export with full geometry outside Git (and private endpoints remain redacted).
4. **No live nighttime permissions or real DEM/VIIRS rasters:** All built-in public sites remain `access_status: "unknown"` in `retained` mode; real HRDEM/MRDEM profiles, surveyed building footprints, and qualified VIIRS rasters remain separate approved work.
5. **No uncalibrated probability claims:** `probability_claim_status` is fixed to `"uncalibrated-withheld"` across every M6.4 module per [ADR 0002](../../../decisions/0002-provider-fidelity.md). Field calibration is optional and unperformed.
6. **Related decisions & specs:** [PRD 0001](../../../prd/0001-observing-trip.md), [RFC 0001](../../../rfc/0001-replay.md), [ADR 0001](../../../decisions/0001-forecast-availability.md), [ADR 0002](../../../decisions/0002-provider-fidelity.md).

## Reproduction commands

Run from the repository root:

```sh
# 1. Combined M6.4 integration test (HTTP pipeline + expired replay + M5 diff + Playwright)
#    plus M6.4.4 unit & browser suites
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_m6_epic4_integration.mjs \
  poc/map/server/avalon/test_site_alternatives.mjs \
  poc/map/server/avalon/test_site_alternatives_browser.mjs

# 2. M6.4.1–M6.4.3 Python regression suites
PYTHONPATH=poc/map/server:. \
  /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python -B -m unittest \
  poc.map.server.avalon.test_site_shortlist \
  poc.map.server.avalon.test_local_routing \
  poc.map.server.avalon.test_site_viewing_direction -v
```
