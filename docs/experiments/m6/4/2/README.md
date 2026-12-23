# M6.4.2 · Route outbound and return legs locally

December 23, 2026 · [Issue #839](https://github.com/TusharSariya/advancedWeather/issues/839) · [Parent #820](https://github.com/TusharSariya/advancedWeather/issues/820) · [Upstream M6.4.1 (#836)](https://github.com/TusharSariya/advancedWeather/issues/836) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `c4e742f91dfd5cce2c4f5d0677bc4060b183bc01` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 hosted routing requests**, **0 provider bytes**.

## Summary

M6.4.2 adds [`local_routing.py`](../../../../../poc/map/server/avalon/local_routing.py) and the loopback-guarded `POST /avalon/routes/round-trip` endpoint in [`routes.py`](../../../../../poc/map/server/avalon/routes.py) (`avalon-local-routing/v1`). It computes separate departure, outbound drive, setup, observing, pack-up, and return legs over the `#738` local OSRM directed road-graph contract ([`reference.json`](../../../m5/693-acquisition/738-routing/reference.json)) or an explicit validated `avalon-osrm-graph/v1` snapshot. It enforces outbound, return, and round-trip drive caps plus `return_deadline_utc` on each leg, **never falls back to straight-line/haversine travel time** when graph coverage is missing, preserves `#836` access dispositions, and keeps private coordinates out of serialized metadata and audit logs.

## Inputs and OSRM provenance

| Source / Fixture | Edition / Timestamp | Licence & Attribution | Evidence Mode | Notes |
|---|---|---|---|---|
| Pinned `#738` OSRM summary ([`reference.json`](../../../m5/693-acquisition/738-routing/reference.json)) | `newfoundland-and-labrador-261201.osm.pbf` · replication `2026-12-01T20:58:13Z` | `ODbL 1.0` · `© OpenStreetMap contributors` | `retained` (`static_osrm_model`) | Directed St. John's → Whitbourne (`4179.7 s`, `89819.2 m`, snaps `11.6 m` / `491.2 m`) and Whitbourne → St. John's (`4112.2 s`, `88619.2 m`). Built with `overview=false`, so `geometry` is explicitly `null` (`unavailable_in_summary_reference`), never fabricated straight-line points. |
| Simulated `avalon-osrm-graph/v1` fixtures (in [`test_local_routing.py`](../../../../../poc/map/server/avalon/test_local_routing.py)) | `synthetic-avalon-test.osm.pbf` · `2026-12-20T00:00:00Z` | Synthetic unit-test fixture | `simulation` (`simulated: true`) | Tests 125-minute vs 90-minute caps, missing/null edges, multi-hop geometry stitching, private endpoint redaction, stale/expired/corrupt graphs, late-cutoff edge exclusion, and return-window closures/detours. |

### Replay timestamps (`UTC` joins, `America/St_Johns` display)

- **Negative / default replay:** Cutoff `2026-12-23T21:00:00Z` (`17:30 NST`), departure `2026-12-23T22:00:00Z` (`18:30 NST`), return deadline `2026-12-24T04:00:00Z` (`00:30 NST`).
- **St. John's ↔ Whitbourne midnight-crossing replay (`#738` retained):** Cutoff `2026-12-23T21:00:00Z` (`17:30 NST`), departure `2026-12-23T23:00:00Z` (`19:30 NST`), return deadline `2026-12-24T05:00:00Z` (`01:30 NST`), `setup_seconds: 900`, `packup_seconds: 600`, `crosses_local_midnight: true`.
- **DST test vectors:** Ambiguous fall-back `2026-11-01T01:30:00` rejected (`ambiguous_dst_instant`), spring-forward gap `2026-03-08T02:30:00` rejected (`nonexistent_dst_instant`), explicit offsets `-02:30` / `-03:30` accepted.

No raw provider payloads, API keys, private coordinates, or personal routes are committed.

## Leg schedule & contract (`avalon-local-routing/v1`)

For each candidate (supplied via `shortlist` from [`site_shortlist.py`](../../../../../poc/map/server/avalon/site_shortlist.py) or explicit redacted `candidates`), `route_round_trip` computes:

| Field | Definition |
|---|---|
| `departure_utc` / `departure_local` | Scheduled departure from origin (RFC 3339 UTC + `America/St_Johns` display) |
| `outbound_drive_seconds` | Directed shortest-path duration `origin -> site_id` (`0` for `home`) |
| `arrival_utc` / `arrival_local` | `departure_utc + outbound_drive_seconds` |
| `setup_seconds` | On-site setup before observing starts |
| `observing_start_utc` / `observing_start_local` | `arrival_utc + setup_seconds` |
| `latest_feasible_finish_utc` / `_local` | **Backwards bound:** `return_deadline_utc - return_drive_seconds - packup_seconds` |
| `observing_end_utc` / `observing_end_local` | Requested `observing_start + desired_observing_seconds` when supplied; else `max(observing_start, latest_feasible_finish)` |
| `usable_observing_seconds` / `max_feasible_observing_seconds` | Elapsed observing duration and deadline-capped maximum |
| `packup_seconds` | On-site pack-up before return departure |
| `return_departure_utc` / `return_departure_local` | `observing_end_utc + packup_seconds` |
| `return_drive_seconds` | Directed shortest-path duration `site_id -> origin` evaluated at `return_departure_utc` (`0` for `home`) |
| `return_arrival_utc` / `return_arrival_local` | `return_departure_utc + return_drive_seconds` |
| `total_drive_seconds` | `outbound_drive_seconds + return_drive_seconds` |
| `slack_seconds` | `return_deadline_utc - return_arrival_utc` |
| `crosses_local_midnight` | `true` when `departure_local.local_date != return_arrival_local.local_date` |

### Key invariants enforced

- **Per-leg caps & deadlines:** Enforces `max_outbound_drive_seconds`, `max_return_drive_seconds`, `max_round_trip_drive_seconds`, `return_deadline_utc`, and `min_observing_seconds`. Violations set `status: "excluded"`, `route_status: "excluded"`, `can_recommend: false`, and structured reasons (`drive_cap_exceeded`, `outbound_drive_cap_exceeded`, `return_drive_cap_exceeded`, `round_trip_drive_cap_exceeded`, `return_deadline_exceeded`, `no_observing_time`, `insufficient_observing_time`) while preserving the full leg breakdown.
- **Zero straight-line fallback:** Missing graph edges, one-way-only graphs, null OSRM durations, missing/symlink/corrupt/stale/expired graphs, or graphs received after `decision_cutoff_utc` mark affected away routes `status: "unavailable"`, `route_status: "unavailable"`, `duration_seconds: null`, `total_distance_meters: null`, `straight_line_fallback_used: false` (`missing_road_graph_coverage` or specific graph reason).
- **Home baseline:** `kind == "home"` or `site_id == "home"` uses `0` drive seconds with `road_geometry_required: false`, still runs when the road graph is unavailable, and still enforces setup, pack-up, `min_observing_seconds`, and `return_deadline_utc`.
- **Site access preservation (`#836`):** A road never overrides `excluded` (`access_status: "closed"`) or `unresolved` (`access_status: "unknown"`) access from `site_shortlist.py`. Only `route_status == "routed"` **and** `access_status == "verified_open"` sets `can_recommend: true` and `site_disposition: "eligible"`.
- **Geometry & privacy:** Public-to-public multi-hop or direct edges preserve ordered `[lon, lat]` polyline points under `geometry.points` (and optional `encoded_polyline`) for `#841` map rendering without forbidden dictionary keys (`lat`, `lon`, `lng`, `latitude`, `longitude`, `coordinates`, `coord`, `coords`, `gps`). Private/custom/home endpoints emit `geometry: null` (`geometry_status: "redacted_private_endpoint"`).
- **ADR 0001 / ADR 0002:** Late graph receipt or edge `released_at` / `received_at > decision_cutoff_utc` is excluded (`graph_after_cutoff` / `late_edges_excluded`). `probability_claim_status` is fixed to `"uncalibrated-withheld"`.
- **HTTP route (`POST /avalon/routes/round-trip`):** Loopback-guarded via `private_replay(request)`, `Cache-Control: no-store`, 131,072-byte limit, duplicate-key rejection, `400` on validation/DST/privacy errors, `403` on cross-origin, and `AVALON_OSRM_REFERENCE_PATH` override with zero silent fallback.

## Comparison vs. pinned M5 routing / replay

Baseline references: [`#738` routing reference](../../../m5/693-acquisition/738-routing/README.md), [`avalon-reachability`](../../../avalon-reachability/README.md) (`#717`), and [`timed_paths.mjs`](../../../../../poc/map/server/avalon/timed_paths.mjs).

| Aspect | Pinned M5 (`#738` / `#717` / `timed_paths.mjs`) | M6.4.2 Local Round-Trip Router (`#839`) |
|---|---|---|
| Scope | Static 2-anchor summary (`St. John's` ↔ `Whitbourne`) and JS single-site simulation | General directed round-trip routing over `#836` shortlist (`home`, `custom`, `public`) |
| Leg breakdown | Separate outbound/return lookup inside JS simulation only | Unified UTC + `America/St_Johns` schedule with explicit backwards `latest_feasible_finish_utc` |
| Cap enforcement | Outbound driving cap only in `trip_windows.mjs` | Independent outbound, return, and round-trip drive caps plus return deadline and minimum observing checks |
| Missing graph / null duration | CLI script exits 1; UI displays unresolved message | Structured per-site `unavailable` with `missing_road_graph_coverage`, `duration_seconds: null`, `straight_line_fallback_used: false` |
| Geometry handling | `overview=false` only (no geometry field) | Preserves public OSRM `geometry.points` / `encoded_polyline` when supplied; redacts private endpoints; never fabricates polylines |
| `#836` access link | Fixed synthetic access document | Direct `shortlist` ingestion; never overrides `excluded` or `unresolved` access |
| API surface | `GET /avalon/reachability` (fixed fixture) | Adds `POST /avalon/routes/round-trip` (loopback-guarded, `no-store`, `AVALON_OSRM_REFERENCE_PATH` with zero silent fallback) |
| Backwards compatibility | Existing endpoints & tests | Unchanged; all M5/M6.4.1 Python and Node tests remain green |

## Verification results

All checks ran locally with zero network calls and $0 spend:

| Command / Suite | Result |
|---|---|
| `poc.map.server.avalon.test_local_routing` (12) + `test_site_shortlist` (12) + `test_observing_plan` (11) + `test_point_inspector_routes` (3) | **38 / 38 passed** (0.202 s) |
| `test_timed_paths.mjs` + `test_timed_paths_osrm.mjs` | **7 / 7 passed**, 1 skipped (`AW_OSRM_WORKSPACE` unset) (112.9 ms) |
| `docs/experiments/m5/693-acquisition/738-routing/test_routing.py` | **4 / 4 passed** (0.002 s) |

### Critical acceptance test outcomes verified

- **125-minute trip vs. 90-minute cap (round-trip):** Outbound `65 min` (`3900 s`) + return `60 min` (`3600 s`) = `125 min` (`7500 s`) against `max_round_trip_drive_seconds: 5400` → `excluded`, reasons `["drive_cap_exceeded", "round_trip_drive_cap_exceeded"]`, exact leg schedule retained.
- **125-minute leg vs. 90-minute outbound/return cap & deadline:** `125 min` (`7500 s`) single leg fails `5400 s` cap and `90 min` deadline window with `outbound_drive_cap_exceeded`, `return_drive_cap_exceeded`, `return_deadline_exceeded`, `no_observing_time`; `latest_feasible_finish_utc = return_deadline_utc - return_drive_seconds - packup_seconds` verified exactly (`2026-12-23T21:15:00Z`).
- **Missing road graph coverage:** Unmapped site (`cape-spear`), one-way-only site (`outbound` present, `return` missing), and null-duration OSRM edge (`duration_seconds: null`) all return `status: "unavailable"`, `duration_seconds: null`, `straight_line_fallback_used: false`, reason `missing_road_graph_coverage`.
- **St. John's ↔ Whitbourne (`#738` retained):** Exact directed asymmetry preserved (`4179.7 s` / `89819.2 m` outbound vs `4112.2 s` / `88619.2 m` return; snap offset `491.16 m`), crosses local midnight (`19:30 NST` → next day `01:30 NST`), `geometry: null` (`unavailable_in_summary_reference`), access stays `unresolved` (`confirmation_required: true`, `can_recommend: false`).
- **Road geometry & privacy:** Public multi-hop stitched `geometry.points` and `encoded_polyline` preserved; private `custom` endpoint geometry redacted (`redacted_private_endpoint`); recursive check confirmed zero forbidden coordinate keys in output JSON.
- **Stale/expired/corrupt/symlink/late graphs:** All fail closed to `unavailable`/`stale`/`expired` with zero silent fallback to built-in `#738` reference; late edge excluded into `late_edges_excluded`; return-window closure selects detour and rebuilds schedule; outbound-only closure does not block a later reopened return leg.
- **Route endpoint guards:** Loopback/same-origin (`403`), query params (`400`), non-JSON (`400`), duplicate JSON keys (`400`), invalid DST (`400`), forbidden coordinate keys (`400`), and missing `AVALON_OSRM_REFERENCE_PATH` (`graph_status: "unavailable"`, zero silent fallback) verified.

## Limitations and ADR references

- **Summary `#738` reference lacks polyline geometry:** `reference.json` was generated with `overview=false&steps=false` and covers only the two town anchors (`st-johns` ↔ `whitbourne`). Full Avalon road-network geometry export requires a retained local OSRM workspace (`AW_OSRM_WORKSPACE`) outside Git.
- **Static modeled durations only:** `#738` durations reflect OSRM MLD `car.lua` estimates at replication `2026-12-01T20:58:13Z`. Real traffic, winter road conditions, ferry sailings, and observed travel times remain unverified.
- **No uncalibrated probability claims:** `probability_claim_status` is fixed to `"uncalibrated-withheld"` per [ADR 0002](../../../../decisions/0002-provider-fidelity.md).
- **References:** [PRD 0001](../../../../prd/0001-observing-trip.md), [RFC 0001](../../../../rfc/0001-replay.md), [ADR 0001](../../../../decisions/0001-forecast-availability.md), [ADR 0002](../../../../decisions/0002-provider-fidelity.md).

## Handoff notes for M6.4.4 (#841) and M6.5.4 (#845)

- **M6.4.4 (#841):** Render route polylines from `route.outbound.geometry.points` / `route.return.geometry.points` (lon, lat order) only when `geometry_status === "available"`. Show explicit unavailable/summary-only states when `geometry` is `null` (`unavailable_in_summary_reference` or `redacted_private_endpoint`). Display directed outbound/return durations and `schedule` timestamps in `America/St_Johns` with `simulated` vs `retained` provenance badges.
- **M6.5.4 (#845):** Consume `route.status`, `route.site_disposition`, `route.schedule`, `route.reasons`, and `route.straight_line_fallback_used` (`false`). Exclude `route_status === "excluded"` and `status === "unavailable"` candidates from ranking recommendations, and gate `can_recommend` on both feasible round-trip routing and `#836` verified access.

## Reproduction commands

Run from `/Users/tusharsariya/Projects/advancedWeather-839-m6` (or repository root after merge):

```sh
# 1. Python local routing, shortlist, observing plan, and route tests
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest \
  poc.map.server.avalon.test_local_routing \
  poc.map.server.avalon.test_site_shortlist \
  poc.map.server.avalon.test_observing_plan \
  poc.map.server.avalon.test_point_inspector_routes -v

# 2. Node timed paths tests (OSRM live workspace test skips cleanly when AW_OSRM_WORKSPACE is unset)
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_timed_paths.mjs \
  poc/map/server/avalon/test_timed_paths_osrm.mjs

# 3. #738 routing reference offline unit tests
/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest discover -s docs/experiments/m5/693-acquisition/738-routing -v
```
