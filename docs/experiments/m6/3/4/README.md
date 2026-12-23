# M6.3.4 · Schedule the next useful weather check

December 23, 2026 · [Issue #838](https://github.com/TusharSariya/advancedWeather/issues/838) · [Parent #819](https://github.com/TusharSariya/advancedWeather/issues/819) · [Upstream #827](../../2/1/README.md) · [Upstream #828](../1/README.md) · [Upstream #834](../2/README.md) · [Upstream #835](../3/README.md) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `26ecd57f50248684b0679d85246fbb7e8822050d` (`origin/master`).
Cost: **$0 spend**, offline/local synthetic inputs and injected transport callbacks only, **0 live provider requests**, **0 live provider bytes**.

## Summary

M6.3.4 adds [`weather_check_schedule.py`](../../../../../poc/map/server/avalon/weather_check_schedule.py) (`avalon-weather-check-schedule/v1`) and the loopback-guarded route `POST /avalon/weather/check-schedule` in [`routes.py`](../../../../../poc/map/server/avalon/routes.py). It intersects an observing plan's event window (`[valid_start_utc, valid_end_utc]`) with each applicable provider's declared forecast coverage horizon (`wn3`: 360 h / 15 d, `hrdps`: 48 h, `ovation`: 30 m for aurora), enforces ADR 0001 decision-cutoff horizon freezing and late-receipt exclusion, routes bounded on-demand refreshes through [`ProviderCachePolicy`](../../../../../poc/map/server/avalon/provider_cache_policy.py) (`wn3_refresh` / `hrdps_refresh` / `policy.get_or_fetch`), guarantees **zero weather downloads** for distant events, and explicitly reports snapshot age during offline replay with no silent fixture fallback.

## Inputs and dated references

| Input | Kind | Dates / Window (UTC) | Role in M6.3.4 |
|---|---|---|---|
| St. John's & Whitbourne anchors (`st-johns`, `whitbourne`) | Named public candidate sites (no raw private coordinates) | `2026-12-23T21:00:00Z` (`2026-12-23T17:30:00-03:30` NST) | Negative ADR 0001 replay baseline: late receipt exclusion (`12:00Z` receipt vs `11:00Z` cutoff), horizon freeze (`cutoff` 40 d out vs `now` 5 d out), stale/expired offline checks, over-budget & revocation guards |
| Distant eclipse windows (`2026-08-12` and `2027-08-02`) | Synthetic timing fixtures | `2026-08-12T17:00:00Z..19:00:00Z` (checked `2026-01-15T12:00:00Z` NST); `2027-08-02T09:00:00Z..12:00:00Z` (checked `2026-12-23T21:00:00Z` NST) | Proves `state == "distant"`, `download_permitted == False`, `network_fetches == 0` via exploding spy callbacks, exact UTC & `America/St_Johns` (`NDT`/`NST`) entry instants (`-15d` WN3, `-48h` HRDPS), and exclusion of `ovation` for non-aurora events |
| Entering-range progression fixture (`jan-target`) | Synthetic timing + injected transport | `2027-01-03T18:00:00Z..19:00:00Z` checked at `-30d`, `-10d`, and `-24h` | Proves transition `distant` -> `overlapping` (WN3 refreshes, HRDPS stays distant at 0 fetches) -> `in_range` (both bounded-refresh) -> repeat call reuses SQLite at 0 fetches |
| Boundary overlap fixture (`boundary-window`) | Synthetic timing + injected transport | `2027-01-06T17:00:00Z..20:00:00Z` (leads `359..362` from `2026-12-22T18:00:00Z` run) | Proves partial overlap refreshes only covered leads `[359, 360]`, marks tail `18:00Z..20:00Z` uncovered with `next_useful_check_utc` |
| Aurora short-term fixture (`aurora-2026-12-24` & `aurora-short`) | Synthetic timing + injected transport | `2026-12-24T03:00:00Z..05:00:00Z` (and `03:00Z..03:10Z`) | Proves `swpc-ovation` 30 m horizon applies only to `aurora` events (`distant` at `-2h`, `overlapping` at `-15m` for 2 h window, `in_range` for 10 m window) |
| Source coverage definitions | Primary documentation audit | [Sources inventory](../../../../research/sources.csv) | `weathernext-3` / `res_0p1` (`360h`), `eccc-hrdps` / `hrdps-continental-2.5km` (`48h`), `swpc-ovation` / `ovation-aurora-short-term` (`30m`) |

No raw provider payloads, private coordinates, API keys, or real database paths are committed to version control.

## Artifacts

- Scheduler & bounded refresh module: [`weather_check_schedule.py`](../../../../../poc/map/server/avalon/weather_check_schedule.py)
- Loopback-guarded HTTP route in [`routes.py`](../../../../../poc/map/server/avalon/routes.py):
  - `POST /avalon/weather/check-schedule` (same-origin, loopback only, no query parameters, 32 KiB limit, unique JSON keys, `Cache-Control: no-store`, strict RFC 3339 / DST validation, private-coordinate rejection)
- Automated regression tests: [`test_weather_check_schedule.py`](../../../../../poc/map/server/avalon/test_weather_check_schedule.py)

## Provider coverage and state machine

### Declared provider horizons

| Alias | `provider_id` | `product_id` | Horizon | Cadence | Default stale threshold | Event classes | Pricing / cap |
|---|---|---|---|---|---|---|---|
| `wn3` | `weathernext-3` | `res_0p1` | `360h (15d)` | `6h` | `12h` | all | `$0` default, `$20` M6 max cap |
| `hrdps` | `eccc-hrdps` | `hrdps-continental-2.5km` | `48h` | `6h` | `9h` | all | `free_public` (`$0`) |
| `ovation` | `swpc-ovation` | `ovation-aurora-short-term` | `30m` | `5m` | `20m` | `aurora` | `free_public` (`$0`) |

### States (`SCHEDULE_STATES`)

| State | Trigger | Download permitted? | Behavior |
|---|---|---|---|
| `distant` | Event starts after `horizon_anchor_utc + horizon` for every applicable provider | `False` | `network_fetches = 0`, `network_attempts = 0`, zero invented weather, returns exact UTC + `America/St_Johns` `next_useful_check` and chronological `provider_entry_schedule` |
| `overlapping` | Partial horizon coverage (either one provider covers while another is distant, or window extends past a provider's horizon tail) | `True` (covered sub-window only) | Bounded refresh executes ONLY for covered in-range hours (`_floor_hour` clamp on partial tail for WN3); uncovered tail explicitly surfaced with `next_useful_check` |
| `in_range` | Full event window lies within every applicable provider's horizon and fresh cache exists or refresh succeeds | `True` | Runs bounded refresh through `ProviderCachePolicy` (`wn3_refresh`, `hrdps_refresh`, or `policy.get_or_fetch`); repeat calls reuse SQLite at `0` fetches |
| `stale` | Cached record for an active provider is stale (age >= threshold) or expired and was not refreshed to current | `True` (online, if budgeted) | Explicitly marks `stale_providers` / `expired_providers`, schedules immediate check (`next_useful_check_utc = now_utc`), never silently falls back to fixtures |
| `offline` | `offline=True` | `False` | Never invokes any transport callback (`network_attempts = 0`, `network_fetches = 0`); replays eligible cached records with exact `age_seconds`, `age_human`, `received_utc`, `received_local` (`America/St_Johns`), `expires_utc`, `expired`; missing cache stays `unavailable` (`reason="missing"`) |
| `past_window` | Event window ended before `horizon_anchor_utc` | `False` | `network_fetches = 0`, `next_useful_check_utc = None` |

### ADR 0001 and ADR 0002 invariants

- **Horizon freeze:** When `decision_cutoff_utc < now_utc`, horizon reach is anchored at `horizon_anchor_utc = min(now_utc, decision_cutoff_utc)` so future forecast range never leaks into an earlier decision.
- **Late-receipt exclusion:** Cached snapshots with `received_utc > decision_cutoff_utc` or `release_utc > decision_cutoff_utc` are excluded via `ProviderCachePolicy.query_coverage(..., include_unavailable=True)` and counted in `late_excluded_count`.
- **Latest-eligible-edition-per-slot deduplication:** Matching cached rows are grouped by `(spatial_footprint, field, valid_start_utc, valid_end_utc)` and resolved to the latest eligible record by `(received_utc, release_utc, revision, key_id)`. A newer current revision supersedes an older expired revision; a newer expired revision never silently falls back to an older current revision.
- **Strict metadata separation:** Every output carries `invented_weather: False`, `silent_fallback_permitted: False`, `probability_claim_status: "uncalibrated-withheld"`, and explicit `evidence_kind` (`provider`, `retained`, `simulation`, or `unknown`).
- **DST & privacy:** Timestamps require explicit RFC 3339 offsets (or non-ambiguous `America/St_Johns` wall times when passed via `local_start_wall` / `local_end_wall`). Private coordinate keys and bare lat/lon pairs are rejected with `private_coordinates_forbidden`.

## Comparison vs. pinned M5 replay

| Capability | Pinned M5 replay (`#739`, `/avalon/trip-v4`) | M6.3.4 `weather_check_schedule.py` (`#838`) |
|---|---|---|
| Distant events | Assumes a fixed pinned window; no horizon-entry check scheduler | Short-circuits with `state="distant"`, `download_permitted=False`, `network_fetches=0`, exact UTC + `America/St_Johns` entry schedule |
| Partial horizon overlap | Not represented | Explicitly separates `covered_start/end` from `uncovered_tail_start/end` and restricts refreshes to covered hours only |
| Offline snapshot age | No unified age readout across providers | Reports `age_seconds`, `age_human`, `received_utc`, `received_local`, `expires_utc`, `expired`, `stale`, and `clock_conflict` |
| Stale / expired / missing | Returns generic unavailable status | Separates `stale`, `expired`, `receipt_after_cutoff`, `rights_revoked`, and `missing` with zero silent fallback |
| Horizon freeze at cutoff | Enforced on retained DB reads only | Also freezes forecast horizon reach at `min(now_utc, decision_cutoff_utc)` |
| Budget & privacy gates | Separate manual ledger | Enforces `$0` default / `$20` max M6 cap and rejects raw coordinates pre-network |
| Probability claims | No calibrated percentages | Explicitly tagged `probability_claim_status="uncalibrated-withheld"` |

Programmatic comparison is exposed via `compare_schedule_with_pinned_replay(schedule)`.

## Verification results

All checks ran locally in the FastAPI `.venv` with zero network access and zero spend:

| Command / Suite | Result |
|---|---|
| `poc.map.server.avalon.test_weather_check_schedule` (9 test methods) | **9 / 9 passed** |
| `poc.map.server.avalon.test_wn3_refresh` (9 test methods, includes local immutable `m5-wn3.sqlite` replay) | **9 / 9 passed** |
| `poc.map.server.avalon.test_hrdps_refresh` (9 test methods) | **9 / 9 passed** |
| `poc.map.server.avalon.test_provider_cache_policy` (11 test methods) | **11 / 11 passed** |
| Combined 4-suite run | **38 / 38 passed** (0.938 s) |

### Key acceptance check findings

- **Bug caught and fixed during testing:** When a newer valid revision (`20270102T18Z`) was refreshed into the same SQLite store holding an older expired revision (`20261224T18Z`) for the same window, `_inspect_cached_snapshots` initially aggregated both rows and returned `partial_snapshot_expired`. Updated to select the latest eligible record per `(spatial_footprint, field, valid_start_utc, valid_end_utc)` slot (matching `event_index.deduplicate_editions`), so newer current records supersede older expired ones while newer expired records never fall back to older current ones.
- **Distant eclipse (0 downloads):** Both `2026-08-12` (checked `2026-01-15` NST) and `2027-08-02` (checked `2026-12-23` NST) returned `state="distant"`, `download_permitted=False`, `totals.network_fetches=0`, `totals.network_attempts=0`, exploding spy callbacks never invoked, `ovation` excluded, and exact `America/St_Johns` entry times (`NDT -02:30` for July 2027 entries `2027-07-18T06:30:00-02:30` and `2027-07-31T06:30:00-02:30`).
- **Entering range bounded refresh & cache reuse:** Transitioned cleanly `distant` (`-30d`, 0 fetches) -> `overlapping` (`-10d`, 2 WN3 fetches, 0 HRDPS fetches) -> repeat (`0` fetches, `>=2` cache hits) -> `in_range` (`-24h`, bounded WN3 + HRDPS refreshes) -> repeat (`0` fetches).
- **Partial horizon overlap:** Leads `359..362` clipped refresh strictly to covered leads `[359, 360]`; tail `18:00Z..20:00Z` marked uncovered with `next_useful_check_utc`.
- **Offline replay age & missing:** Pre-seeded WN3 record at `18:00:00Z` checked offline at `21:15:30Z` returned `state="offline"`, `age_seconds=11730.0`, `age_human="3h 15m"`, `received_local.iso="2026-12-23T14:30:00-03:30"`, `expired=False`, `network_attempts=0`; uncached HRDPS returned `state="unavailable"`, `reason="missing"`, `snapshot_age=None`.
- **HTTP route (`POST /avalon/weather/check-schedule`):** Returned `200` with `Cache-Control: no-store` for distant eclipse and offline replay; `400` for naive timestamps, private coordinates, and duplicate JSON keys; `403` for cross-origin `Origin`.

## Limitations and evidence boundaries

- **Offline injected transports only:** No live network requests were made to WeatherNext 3, ECCC HRDPS, or NOAA SWPC OVATION in M6.3.4. Live acquisition requires attaching bounded provider transport callbacks (plus explicit spend authorization for WeatherNext 3 if priced).
- **Simulated vs. measured outputs:** Unit tests in `test_weather_check_schedule.py` label synthetic injected payloads `evidence_kind="simulation"`. Retained archive verification relies on `test_wn3_refresh.py`'s immutable read-only check against `m5-wn3.sqlite` (`evidence_kind="retained"`).
- **HRDPS release offset is heuristic:** `hrdps_next_useful_check` uses a 3 h estimated release delay (`estimated_from_cycle_cadence_not_sla`), not a guaranteed publication SLA.
- **No probability claims:** All outputs carry `probability_claim_status="uncalibrated-withheld"` per [ADR 0002](../../../../decisions/0002-provider-fidelity.md).

## Handoff notes for downstream tasks

- **M6.5.4 (`#845`, live V4 trip integration):** Call `evaluate_weather_check_schedule(...)` or `schedule_from_payload({"plan": plan, "now_utc": ...}, policy=policy)` before executing weather reads. Gate V4 live weather pulls strictly on `download_permitted` and per-provider `coverage_state` / `covered_start_utc..covered_end_utc`. Surface `stale_providers`, `expired_providers`, `unavailable_providers`, and `snapshot_age` directly in the decision envelope.
- **M6.6.1 (`#843`, unified Avalon UI):** Consume `POST /avalon/weather/check-schedule` to render the five user-facing states (`distant`, `overlapping`, `in_range`, `stale`, `offline`), display `next_useful_check_local.iso` (`America/St_Johns`) and `provider_entry_schedule` for distant events, and show `snapshot_age.age_human` + `received_local.iso` + `expired` badge during offline replay.

## Reproduction commands

Run from the repository root:

```sh
# 1. M6.3.4 scheduler + upstream M6.3 suites (WN3, HRDPS, ProviderCachePolicy)
PYTHONPATH=poc/map/server /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest -v \
  poc.map.server.avalon.test_weather_check_schedule \
  poc.map.server.avalon.test_wn3_refresh \
  poc.map.server.avalon.test_hrdps_refresh \
  poc.map.server.avalon.test_provider_cache_policy

# 2. Whitespace and diff hygiene
git diff --check 26ecd57f50248684b0679d85246fbb7e8822050d..HEAD
```
