# M6.4.1 · Build a shortlist of public observing sites

December 23, 2026 · [Issue #836](https://github.com/TusharSariya/advancedWeather/issues/836) · [Parent #820](https://github.com/TusharSariya/advancedWeather/issues/820) · [Upstream M6.1.3 (#826)](https://github.com/TusharSariya/advancedWeather/issues/826) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `cd20ed1c2563f291108eb7d87bec59be67d82bbd` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.4.1 adds [`site_shortlist.py`](../../../../../poc/map/server/avalon/site_shortlist.py) and loopback-guarded endpoints in [`routes.py`](../../../../../poc/map/server/avalon/routes.py) (`GET /avalon/sites/catalogue`, `POST /avalon/sites/shortlist`) to produce a deterministic, access-checked shortlist of observing candidates (`avalon-site-shortlist/v1`). It combines dated public Avalon/Terra Nova site metadata, an explicit `home` baseline, and optional manual `custom` pins; deduplicates transitively without dropping user candidates or masking closures; excludes sites that are closed at arrival, close before pack-up/exit, seasonally closed, or gate-locked; and holds missing, stale, expired, conflicting, or simulation-only-in-retained-mode access strictly as `unknown` / `unresolved`.

## Inputs and dated public site records

| Site ID | Kind | Source & Dated Reference | Licence Status | Built-in Access Status |
|---|---|---|---|---|
| `st-johns` | Public town anchor | OSM extract `newfoundland-and-labrador-261201.osm.pbf` via [`reference.json`](../../../m5/693-acquisition/738-routing/reference.json) (replication `2026-12-01T20:58:13Z`) | **Verified** (`ODbL 1.0`, `© OpenStreetMap contributors`) | `unknown` (anchor only; no verified nighttime parking/gate/observing record) |
| `whitbourne` | Public town anchor | Same OSM extract via [`reference.json`](../../../m5/693-acquisition/738-routing/reference.json) (`2026-12-01T20:58:13Z`) | **Verified** (`ODbL 1.0`) | `unknown` (anchor only) |
| `cape-spear` | Public NHS candidate | Parks Canada [hours](https://parks.canada.ca/lhn-nhs/nl/spear/visit/heures-hours) (checked `2026-12-21`, modified `2026-11-19`) and [notices](https://parks.canada.ca/lhn-nhs/nl/spear/info/avis-notices) (`2025-07-14`) per [`32-access-evidence`](../../../32-access-evidence/README.md) | **Unverified** redistribution/archive licence (public webpage) | `unknown` (building hours are not gate hours; construction bulletin ended `2026-12-12`) |
| `sandy-pond` | Public dark-sky candidate | Parks Canada [dark sky](https://parks.canada.ca/pn-np/nl/terranova/nature/ciel-sky) (checked `2026-12-21`, modified `2025-03-10`) and [harvest guidance](https://parks.canada.ca/pn-np/nl/terranova/nature/forets-forests/visit) (`2026-10-13`..`2027-01-31`) per [`source-parks`](../../../source-parks/README.md) | **Unverified** redistribution/archive licence (public webpage) | `unknown` (designation and conditional plowing do not grant nighttime access) |
| `ochre-hill` | Public dark-sky candidate | Parks Canada Terra Nova viewing list (`2026-12-21`) | **Unverified** redistribution/archive licence | `unknown` |
| `blue-hill` | Public dark-sky candidate | Parks Canada Terra Nova viewing list (`2026-12-21`) | **Unverified** redistribution/archive licence | `unknown` |

### Replay dates and test windows

- **Negative / default replay (`America/St_Johns` display, UTC join):** Cutoff `2026-12-23T21:00:00Z` (`2026-12-23T17:30:00-03:30` NST), visit arrival `2026-12-23T22:00:00Z` (`18:30` NST), pack-up end `2026-12-23T23:30:00Z` (`20:00` NST), exit `2026-12-23T23:35:00Z` (`20:05` NST).
- **Positive upcoming event-date fixture (simulated only):** `2027-01-10T01:30:00Z` to `2027-01-10T04:05:00Z` (`2027-01-09 22:00` to `2027-01-10 00:35` NST, crossing local midnight) with cutoff `2027-01-09T22:00:00Z`. Explicitly tagged `evidence_mode: "simulation"`, `simulated: true`, and `probability_claim_status: "uncalibrated-withheld"`.
- **DST test vectors:** Ambiguous fall-back `2026-11-01T01:30:00` (rejected without offset; accepted with `-02:30` or `-03:30`) and nonexistent spring-forward gap `2026-03-08T02:30:00` (rejected).

No raw provider payloads, API keys, private coordinates, or personal routes are committed.

## Shortlist contract and implementation

- **Module:** [`site_shortlist.py`](../../../../../poc/map/server/avalon/site_shortlist.py) (stdlib only, reuses strict RFC 3339 / `America/St_Johns` / canonical SHA-256 helpers from [`observing_plan.py`](../../../../../poc/map/server/avalon/observing_plan.py)).
  - **Catalogue (`get_public_catalogue`, `load_site_catalogue`):** Exposes dated metadata for the 6 verified public records above. External local JSON catalogues are read with symlink rejection, 1 MiB cap, schema validation, and zero private-coordinate tolerance. A missing, corrupt, symlinked, or empty caller catalogue returns `evidence_status: "unavailable"` with `silent_fallback_permitted: false` — never falling back silently to the built-in catalogue.
  - **User candidates & transitive deduplication (`_deduplicate_candidates`):** Always includes `home` (baseline synthesized with `access_status: "unknown"` if omitted) and all `custom_candidates`. Uses order-independent Union-Find over canonical IDs, normalized aliases, and opaque `spatial_ref` keys. Merging promotes role priority (`home` > `custom` > `public`), retains all roles in `candidate_roles`, records merges in `deduplication_log`, and unions all access/restriction records so a duplicate entry can never mask a closure.
  - **6-component access evaluation (parity with [`site_access.mjs`](../../../../../poc/map/server/avalon/site_access.mjs) and [`#32`](../../../32-access-evidence/README.md)):** Evaluates `road_endpoint`, `parking`, `walk`, `observing_position`, `exit`, and `gate` across their occupied UTC intervals plus explicit `opening_hours` (in `America/St_Johns`, including overnight windows), `seasonal_closures` (UTC or `MM-DD` winter wrap), and `gate` rules.
  - **Disposition precedence (V4 / ADR 0002):**
    1. Conflicting active allow/deny without valid supersession -> `unresolved` / `unknown` (`conflicting_evidence`).
    2. Active hard closure -> `excluded` / `closed` (`closed_at_arrival`, `closes_before_packup`, `seasonal_closure`, `gate_locked`, `access_closed`, `reservation_unavailable`).
    3. Missing, incomplete, stale, expired (including stale closure `stale_denial: true`), catalogue-stale (> 7 days old), or simulation-in-retained-mode evidence -> `unresolved` / `unknown`.
    4. Verified unexpired coverage across every required component and declared schedule -> `eligible` / `verified_open` (`access_verified`).
  - **ADR 0001 decision cutoff:** Records with `released_at > decision_cutoff_utc` or `received_at > decision_cutoff_utc` are excluded from the evaluation and listed in `late_records_excluded`.
  - **Privacy & ADR 0002:** Forbidden keys (`lat`, `lon`, `lng`, `latitude`, `longitude`, `coordinates`, `coord`, `coords`, `gps`) are rejected recursively in both inputs and outputs. `probability_claim_status` is fixed to `"uncalibrated-withheld"`.
  - **Deterministic revision:** Computes `shortlist_revision` as a canonical SHA-256 hash over decision cutoff, visit interval, vehicle, evidence mode/status, catalogue ID, late record IDs, and bucketed site dispositions.
- **API routes in [`routes.py`](../../../../../poc/map/server/avalon/routes.py):**
  - `GET /avalon/sites/catalogue` (loopback-guarded, `no-store`, same-origin; returns `503` if `AVALON_SITE_CATALOGUE_PATH` is set and unreadable/invalid).
  - `POST /avalon/sites/shortlist` (loopback-guarded, `no-store`, same-origin, max 65,536 bytes, duplicate-key rejection, `application/json` required, `400` on invalid timestamps/DST/private coordinates, `413` on oversized bodies, honors `AVALON_SITE_CATALOGUE_PATH` with zero silent fallback).
- **Regression tests:** [`test_site_shortlist.py`](../../../../../poc/map/server/avalon/test_site_shortlist.py).

## Comparison vs. pinned M5 replay

Baseline references: [`avalon-reachability/access`](../../../avalon-reachability/access/README.md) (`#714`) and [`m6/1/3`](../../1/3/README.md) (`#826`).

| Aspect | Pinned M5 replay (`#714` / `#739`) | M6.4.1 Site Shortlist (`#836`) |
|---|---|---|
| Candidate set | Two fixed public town anchors (`stjohns`, `whitbourne`) and one synthetic `synthetic-candidate` in `simulated-access.json` | 6 dated public Avalon/Terra Nova records + explicit `home` baseline + arbitrary redacted `custom_candidates` |
| Deduplication | None (fixed pair) | Order-independent transitive Union-Find over canonical ID, normalized alias, and opaque `spatial_ref` with audit log |
| Opening hours & seasonal rules | Component-level gate bounds in `site_access.mjs` only | Adds `America/St_Johns` weekday/overnight schedule checks (`closed_at_arrival`, `closes_before_packup`), UTC/`MM-DD` seasonal closures, and explicit `gate_locked` |
| Unknown vs. closed separation | Handled per single site inside JS replay | Structured 3-bucket shortlist (`eligible`, `excluded`, `unresolved`) with per-site reasons and human-readable explanations |
| Missing/stale catalogue handling | Static fixture files served directly | Explicit `evidence_status: "unavailable"` / `"stale"` with `silent_fallback_permitted: false` (including `AVALON_SITE_CATALOGUE_PATH` guard) |
| API surface | `GET /avalon/reachability` (fixed fixture) | Adds `GET /avalon/sites/catalogue` and `POST /avalon/sites/shortlist` behind existing loopback guard |
| Backwards compatibility | Existing M5 endpoints and tests | Unchanged; `site_access.mjs`, `observing_plan.py`, `plan_binding.mjs`, and `#32`/`#92` proofs remain untouched and green |

## Verification results

All checks ran locally with zero network access and $0 spend:

| Command / Suite | Result |
|---|---|
| `poc.map.server.avalon.test_site_shortlist` (12 tests) + `test_observing_plan` (11) + `test_point_inspector_routes` (3) | **26 / 26 passed** (0.167 s) |
| `test_site_access.mjs` (12) + `test_plan_binding.mjs` (10) + `test_observing_plan.mjs` (7) | **29 / 29 passed** (296 ms) |
| `docs/experiments/32-access-evidence/check.py` | **PASS** (18 synthetic checks) |
| `docs/experiments/32-access-evidence/check_winter.py` | **PASS** (12 winter evidence checks) |
| `docs/experiments/source-parks/proof.py` | **PASS** (closure, designation, hours, cutoff, fallback, route parity) |

### Key negative test outcomes verified

- Nearby public site closed at arrival (`18:30` NST vs `08:00`–`18:00` NST) -> `excluded` (`closed_at_arrival`).
- Site open at arrival (`18:30` NST) closing before pack-up/exit (`19:30` vs `20:05` NST) -> `excluded` (`closes_before_packup`).
- Locked gate -> `excluded` (`gate_locked`); winter wrap seasonal closure (`11-01`..`04-30`) -> `excluded` (`seasonal_closure`).
- Gate closing at `23:30Z` before exit at `23:35Z` -> `excluded` (`closes_before_packup`).
- Missing `parking`, expired record, expired closure (`stale_denial: true`), `permission: "unknown"`, conflicting allow/deny, and simulated record in retained mode -> all `unresolved` / `unknown`, **zero** promoted to `eligible`.
- Closure received at `21:01Z` excluded from `21:00Z` replay (`late_records_excluded`), applied at `21:01Z`. Late `allowed` notice at `21:05Z` never promotes `unknown` site.
- Missing file, corrupt JSON, symlink catalogue, stale catalogue (> 7 days), and `use_catalogue: false` with empty sites -> explicit `unavailable` / `stale`, zero silent fallback.
- Ambiguous DST fall-back, spring-forward gap, duplicate JSON keys, forbidden coordinate keys (`lat`, `lon`, `lng`, `latitude`, `longitude`, `coordinates`, `gps`), cross-origin requests, query strings, and wrong content-type -> rejected (`400`/`403`).

## Limitations and ADR references

- **No live provider collection or real nighttime permission:** Built-in catalogue records establish public site identity and dated policy context only. None carry live gate/parking/surface/observing confirmation; therefore all 6 real public sites evaluate to `unknown` / `unresolved` until qualified access evidence is supplied.
- **No uncalibrated probability claims:** `probability_claim_status` is fixed to `"uncalibrated-withheld"` per [ADR 0002](../../../../decisions/0002-provider-fidelity.md).
- **No travel/routing time calculation:** Exact drive durations, parking-walk times, and route closure checks belong to downstream tasks; raw private coordinates are strictly prohibited in shortlist requests/responses.
- **References:** [PRD 0001](../../../../prd/0001-observing-trip.md), [RFC 0001](../../../../rfc/0001-replay.md), [ADR 0001](../../../../decisions/0001-forecast-availability.md), [ADR 0002](../../../../decisions/0002-provider-fidelity.md).

## Handoff notes for M6.4.2 (#839) and M6.4.3 (#840)

- **M6.4.2 (#839):** Call `build_site_shortlist` (or `POST /avalon/sites/shortlist`) with the active `decision_cutoff_utc` and visit window. Route only `eligible` sites (plus explicitly flagged `unresolved` sites when showing "confirmation required") into round-trip travel/ferry/ETA computation. Keep exact private coordinates in memory (via `plan_binding.mjs`'s `getSessionCoordinates`) and pass only redacted IDs/opaque `spatial_ref` keys into shortlist payloads.
- **M6.4.3 (#840):** Display all three shortlist buckets distinctly (`eligible`, `excluded` with `reasons`/`explanations`, and `unresolved` with missing/stale/conflict reasons), preserve `simulated` vs `retained` provenance badges, and never treat `unknown` access as open or invent uncalibrated percentages.

## Reproduction commands

Run from `/Users/tusharsariya/Projects/advancedWeather-836-m6` (or repository root after merge):

```sh
# 1. Python shortlist, observing plan, and route tests
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest \
  poc.map.server.avalon.test_site_shortlist \
  poc.map.server.avalon.test_observing_plan \
  poc.map.server.avalon.test_point_inspector_routes -v

# 2. Node access, plan binding, and observing plan tests
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_site_access.mjs \
  poc/map/server/avalon/test_plan_binding.mjs \
  poc/map/server/avalon/test_observing_plan.mjs

# 3. Existing #32 and #92 offline access evidence proofs
/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python -B docs/experiments/32-access-evidence/check.py
/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python -B docs/experiments/32-access-evidence/check_winter.py
/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python -B docs/experiments/source-parks/proof.py
```
