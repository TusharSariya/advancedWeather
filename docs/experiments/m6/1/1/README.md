# M6.1.1 · Versioned observing plan contract

December 23, 2026 · [Issue #822](https://github.com/TusharSariya/advancedWeather/issues/822) · [Parent #817](https://github.com/TusharSariya/advancedWeather/issues/817) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `c69c82e7ec6a5510488f861324277ee8dfebccb8` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.1.1 defines the versioned Avalon Observing Plan contract (`avalon-observing-plan/v1`) across a JSON Schema Draft 2020-12 file, a Python validator/store module, a parity JavaScript/ESM validator/store module, and loopback-guarded validation routes. It unifies M5's separated selections—map pins, dated event catalogue picks, V4 Trip settings, and the explicit `#739` pinned replay—behind a single deterministic SHA-256 `revision` hash that drives invalidation across `map`, `compare`, and `trip`.

## Inputs and dated references

| Input | Kind | Dates / Window (UTC) | Role in M6.1.1 |
|---|---|---|---|
| St. John's & Whitbourne anchors (`st-johns`, `whitbourne`) | Public synthetic town anchors (`event_geometry.PUBLIC_SITES`) | `2026-12-23T21:00:00Z` | Negative replay checks (late receipts, missing/stale/expired inputs, no silent fallback) and explicit `#739` pinned-replay selection |
| Retained WeatherNext 3 360-lead pin (`#739` / `#777`) | Retained provider cache (read-only immutable SQLite check) | Init `2026-12-22T18:00:00Z`; complete receipt `2026-12-23T03:36:28.113539Z`; expires `2026-12-30T03:22:10Z` | Verified M5 baseline parity (`v4_replay --require-retained`: 1,024 native values, 36/64 paired members, 0 provider requests) |
| Bundled Horizons `sun` / `moon` samples (`event_geometry.DECEMBER`) | Retained computed reference (`m4.sky`) | `2026-12-23T00:00:00Z` to `2026-12-23T03:00:00Z` (hourly, expires `2026-12-29T18:11:12Z`) | Checked locally for exact sample timestamps and non-missing expiry |
| Bundled Horizons `jupiter` reference (`event_geometry.JANUARY`) | Computed reference (`m4.sky`, `expires: None`) | `2027-01-10T00:00:00Z` to `2027-01-10T05:00:00Z` (positive test interval `01:30Z`–`02:00Z`) | Positive upcoming-event-date fixture; explicitly marked `stale` (`missing_expires`) because the bundled reference carries no expiry or complete replay receipt |
| Newfoundland midnight crossing fixture | Synthetic RFC 3339 timing fixture | `2026-12-23T23:30:00-03:30` (`2026-12-24T03:00:00Z`) to `2026-12-24T01:30:00-03:30` (`2026-12-24T05:00:00Z`) | Positive UTC ↔ `America/St_Johns` round-trip and cross-language hash parity vector |
| DST transition fixtures (`America/St_Johns`) | Synthetic wall-time fixtures | Fall-back `2026-11-01T01:30:00` (`-02:30` NDT vs `-03:30` NST); spring-forward `2026-03-08T02:30:00` | Negative rejection of ambiguous and nonexistent wall times without explicit offset; positive disambiguation with offset |

No raw provider payloads, private coordinates, personal routes, or revision hashes are committed to version control.

## Schema and module artifacts

- JSON Schema (Draft 2020-12): [`observing_plan.schema.json`](../../../../../poc/map/server/avalon/observing_plan.schema.json)
- Python module (stdlib only): [`observing_plan.py`](../../../../../poc/map/server/avalon/observing_plan.py)
- JS/ESM parity module (sync pure-JS SHA-256 + `Intl.DateTimeFormat`): [`observing_plan.mjs`](../../../../../poc/map/server/avalon/observing_plan.mjs)
- Loopback-guarded routes in [`routes.py`](../../../../../poc/map/server/avalon/routes.py):
  - `GET /observing_plan.mjs`
  - `GET /observing_plan.schema.json` and `GET /avalon/observing-plan/schema`
  - `POST /avalon/observing-plan/validate` (`no-store`, same-origin/loopback, max 16,384 bytes, duplicate-key rejection, private-coordinate rejection, zero silent fallback)
- Automated regression tests:
  - [`test_observing_plan.py`](../../../../../poc/map/server/avalon/test_observing_plan.py)
  - [`test_observing_plan.mjs`](../../../../../poc/map/server/avalon/test_observing_plan.mjs)

All objects in the schema declare `"additionalProperties": false`, explicitly forbidding `lat`, `lon`, `lng`, `latitude`, `longitude`, `coordinates`, `coord`, `coords`, and `gps` fields in persisted or shared plans.

## PRD 0001, RFC 0001, ADR 0001, ADR 0002, and V4 (#682) mapping

| Reference | Requirement | Observing Plan v1 mapping |
|---|---|---|
| [PRD 0001](../../../../prd/0001-observing-trip.md) R1 | Target, method, time zone, continuity rule, local midnight crossing | `event`, `observing_mode.method` (`visual`/`camera`/`telescope`), `observing_mode.timing_mode` (`continuous`/`scheduled`), `minimum_continuous_seconds`, `interval.display_timezone = "America/St_Johns"`, `interval.crosses_local_midnight` |
| PRD 0001 R2 | Readiness, return deadline, access/drive limits, origin alias separate from destination | `observer.origin_ref` (`public-site` or redacted `session-alias`), `observer.candidate_site_ids`, `observer.map_pin_ref`, `constraints.setup_minutes`, `pack_up_minutes`, `cooldown_minutes`, `max_outbound_drive_seconds`, `return_deadline_utc` |
| PRD 0001 R3 | Target provenance, horizon/darkness constraints, explicit missing evidence | `event.provider`, `constraints.darkness_preference`, `constraints.min_horizon_clearance_deg`, `evidence_state.unavailable_reasons` |
| PRD 0001 R4 | Paired comparison parameters & switch hurdle | `constraints.switch_hurdle`, `constraints.prices`, `constraints.preferred_round_trip_drive_hours`, `observing_mode.path_models`; bridged losslessly to/from M5 V4 settings |
| PRD 0001 R5 | Freshness, late-forecast rejection, expiry, unknown stays unknown | `decision_cutoff` (`cutoff_utc`, `as_of_utc`, `expires_utc`, `freshness_status`, `stale_reasons`), `evaluate_receipts` / `evaluateReceipts`, `evidence_state.silent_fallback_permitted = false` |
| PRD 0001 R6 | Label illustrative/uncalibrated results; protect private positions | `event.evidence_kind` (`provider`/`retained`/`simulation`/`unknown`), `evidence_state.probability_claim_status` (`none`/`provider-attributed-only`/`uncalibrated-withheld`), `private_coordinates_redacted`, forbidden coordinate keys |
| [RFC 0001](../../../../rfc/0001-replay.md) | Versioned offline replay input, cutoff freeze, new decision ID on refresh, paired scenario hypotheses | `schema_version = "avalon-observing-plan/v1"`, canonical SHA-256 `revision`, `observing_mode.path_models`, `check_decision_binding` / `ObservingPlanStore` invalidating stale revisions across `map`, `compare`, and `trip` |
| [ADR 0001](../../../../decisions/0001-forecast-availability.md) | Separate release, receipt, valid, and decision instants; UTC join, `America/St_Johns` display; exclude late info | `event.provider.{release_utc,receipt_utc,expires_utc}`, `decision_cutoff.cutoff_utc`, strict RFC 3339 offset parsing, DST ambiguity/gap rejection, `receipt_after_cutoff` exclusion |
| [ADR 0002](../../../../decisions/0002-provider-fidelity.md) | Traceable provider provenance; no silent fixture fallback; no uncalibrated trip-success probability claims | Explicit `evidence_kind` and `provider.content_sha256`, `silent_fallback_permitted: const false`, `probability_claim_status` enum (rejects `"calibrated"`), explicit `unavailable`/`stale`/`expired` states |
| V4 ([#682](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)) | Observer timing modes, prices, switch hurdle, legacy sensitivity, physical path hypotheses | Lossless `from_v4_settings` / `to_v4_settings` (Python) and `fromV4Settings` / `toV4Settings` (JS) bridge |

## Comparison vs. pinned M5 replay

Baseline verified directly from [`docs/experiments/m5/v4/replay/README.md`](../../../m5/v4/replay/README.md) using `poc.map.server.avalon.v4_replay --require-retained`:

- **M5 baseline result (unchanged):** 1,024 native WeatherNext 3 values, 116/128 St. John's and 106/128 Whitbourne eligible town-hours, 36/64 paired members, 0 values at initialization (`late_parent`), 0 values for missing revision (`revision_not_indexed`), `eventMissingMass = 1`, opening unknown margin `[-1.08, 0.92]`, conditional margin `[0.12, 0.52]`, tie weight `0.54`, sampling allowance `0.13239375566353537`, cold `415.42 ms`, warm `251.51–255.03 ms`, `providerRequests = 0`, `providerBytes = 0`, `blockedNetworkAttempts = 0`.
- **What changed in M6.1.1:**

| Aspect | Pinned M5 replay (`#739`) | M6.1.1 Observing Plan v1 (`#822`) |
|---|---|---|
| Selection state | Split across 4 places: `point_selection.mjs`, `event_catalogue.py`, `v4_settings.mjs` (`localStorage`), and hardcoded `_trip_v4_retained` | Unified into one validated `avalon-observing-plan/v1` document |
| Pinned `#739` replay loading | Always hardcoded in `/avalon/trip-v4` (`v4_trip.mjs` notes map pin, scrubber, and origin do not affect it) | Explicit opt-in only via `plan_kind: "pinned-replay"` and `replay_ref.explicit_selection: true`; non-replay plans must set `replay_ref: null` |
| Cross-view invalidation | No shared revision token tying Map, Compare, and Trip | Canonical SHA-256 `revision` over decision-affecting fields invalidates `map`, `compare`, and `trip` and rejects stale-revision decision reuse |
| Time & DST handling | Individual module ISO parsers (`datetime.fromisoformat` / `Date.parse`) | Shared strict RFC 3339 offset parser in Python + JS; explicitly rejects ambiguous DST fall-back wall times, nonexistent spring-forward gaps, and offset mismatches |
| Missing/stale/expired inputs | Handled per-endpoint | Unified `freshness_status`, `evidence_state.status`, `stale_reasons`, `unavailable_reasons`, and `silent_fallback_permitted: false` |
| M5 backwards compatibility | Existing routes & UI | All existing M5 endpoints and tests remain untouched and green; `to_v4_settings` / `toV4Settings` projects back losslessly |

## Verification results

All checks ran locally with zero outbound network access and zero spend:

| Command / Suite | Result |
|---|---|
| `poc.map.server.avalon.test_observing_plan` (Python 3.14 venv) | **11 / 11 passed** (0.113 s) |
| `poc/map/server/avalon/test_observing_plan.mjs` (Node v26.5.0) | **7 / 7 passed** (118 ms), including byte-for-byte Python ↔ JS SHA-256 parity |
| `test_v4*.py` via offline `uv` environment | **85 / 85 run: OK** (2 skipped opt-in cache flags; 3.033 s) |
| `test_event_catalogue`, `test_event_geometry`, `test_recheck_history`, `test_timeline_index`, `test_observing_methods` | **32 / 32 passed** (0.108 s) |
| `test_v4_settings.mjs`, `test_trip_options.mjs`, `test_point_selection.mjs` | **12 passed, 0 failed, 1 skipped** (opt-in `DIRECTION_REPLAY=1`) |
| `poc.map.server.avalon.v4_replay --require-retained` | **Exit 0**, `immutableStores: 1`, `blockedNetworkAttempts: 0`, `providerRequests: 0`, `providerBytes: 0` |

Note on test environment: the sibling M4 venv (`/Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python`) does not have `numpy`, so 11 tests inside `test_v4*.py` that import `numpy` via `m4.wn3.expanded` require the offline `uv run --offline --with ...` command documented in the M5 replay report. The new `observing_plan.py` module uses Python stdlib only.

### Recorded cross-language parity vector

- Input interval: `2026-12-23T23:30:00-03:30` to `2026-12-24T01:30:00-03:30` (`America/St_Johns`), cutoff `2026-12-23T21:00:00Z`, `plan_id = "parity-check-01"`.
- Normalized UTC: `2026-12-24T03:00:00Z` to `2026-12-24T05:00:00Z` (`crosses_local_midnight: true`).
- Local display (`start_local` / `end_local`): `2026-12-23T23:30:00-03:30` (`NST`, `fold: 0`, `local_date: "2026-12-23"`) to `2026-12-24T01:30:00-03:30` (`NST`, `fold: 0`, `local_date: "2026-12-24"`).
- Canonical SHA-256 `revision` (identical in Python and JS): `3f1ed470b970dfcf928826e4f1258007af2e881557b0e12b670d8f5fd17445c2`.

## Limitations and evidence boundaries

- **No live provider collection or field calibration:** All new contract tests run offline using synthetic metadata or references to already-retained public anchors. They do not verify forecast skill or establish calibrated trip-success probabilities (per ADR 0002, `probability_claim_status` forbids uncalibrated claims).
- **UI wiring deferred to child tickets:** `index.html` is intentionally unchanged in M6.1.1 so this task stays strictly scoped to the contract, validators, store, and validation endpoints.
- **Bundled `jupiter` reference lacks expiry:** The `2027-01-10` Horizons reference in `m4.sky` has `expires: None` and no complete historical replay receipt, so the plan correctly reports `freshness_status: "stale"` (`missing_expires`) rather than promoting it to live/ready provider evidence.
- **Optional downstream validation:** Full JSON Schema validation via an external `jsonschema` library is not installed in the local venv; schema-vs-constant parity is verified in `test_observing_plan.py`, and full runtime enforcement is implemented identically in `observing_plan.py` and `observing_plan.mjs`.

## Handoff notes for downstream M6 tasks

- **M6.1.2 (#825):** Build the event picker / selector directly emitting `avalon-observing-plan/v1` `event` + `interval` + `plan_kind` payloads (keeping `#739` pinned replay behind an explicit toggle).
- **M6.1.3 (#826):** Mount `createObservingPlanStore()` in Avalon `index.html` so Map, Compare, and Trip all subscribe to plan changes, bind results via `bindDecision(view, {revision, decisionId})`, and discard results when `getViewDecision(view)` returns `null`.
- **M6.2.1 (#827):** Attach real live/upcoming provider receipts to `evaluate_receipts` / `POST /avalon/observing-plan/validate` with explicit `release_utc`, `receipt_utc`, `valid_utc`, and `expires_utc`.
- **M6.3.1 (#828):** Consume `observer.origin_ref` / `candidate_site_ids` / `constraints` without sending raw private coordinates to shared APIs.
- **M6.5.1 (#837):** Use `observing_plan.schema.json` and `check_decision_binding` in end-to-end replay & invalidation verification.

## Reproduction commands

Run from the repository root (or `/Users/tusharsariya/Projects/advancedWeather-822-m6`):

```sh
# 1. Python observing plan unit + route tests (stdlib + FastAPI/TestClient)
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest poc.map.server.avalon.test_observing_plan -v

# 2. JS/ESM observing plan tests (including Python <-> JS SHA-256 parity)
node --test poc/map/server/avalon/test_observing_plan.mjs

# 3. Existing V4 Python suite + pinned M5 replay verifier (offline uv)
PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest discover -s poc/map/server/avalon -t . -p 'test_v4*.py' -v

PYTHONPATH=poc/map/server:. uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.avalon.v4_replay --require-retained

# 4. Related Avalon Python and JS regression suites
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest poc.map.server.avalon.test_event_catalogue poc.map.server.avalon.test_event_geometry \
  poc.map.server.avalon.test_recheck_history poc.map.server.avalon.test_timeline_index \
  poc.map.server.avalon.test_observing_methods -v

node --test poc/map/server/avalon/test_v4_settings.mjs \
  poc/map/server/avalon/test_trip_options.mjs \
  poc/map/server/avalon/test_point_selection.mjs
```
