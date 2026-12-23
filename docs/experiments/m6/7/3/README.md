# M6.7.3 · M6 Walkthrough and Release Evidence

December 23, 2026 · [Issue #851](https://github.com/TusharSariya/advancedWeather/issues/851) · [Parent Epic #824](https://github.com/TusharSariya/advancedWeather/issues/824) · Upstream [#849](../1/README.md) (`2a65bcf`), [#850](../2/README.md) (`6c5837f`) · [Epic M6.7 Release Index](../README.md) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Clean-checkout base commit: `6c5837fa4caf3d339899d8d5a7374d30e2a98888` (`origin/master`, all 27 preceding M6 work packages merged).
Cost ledger: **`$0.00 / $20.00` spent** across all M6 tasks and this release verification (**0** live provider requests, **0** live provider bytes, **0** external browser requests, **0** blocked network attempts).

> **ADR 0002 Release Honesty Notice:** This document separates **retained provider records**, **synthetic simulations**, and **open release gates**. Two event classes (`planets` and `moon_dark_sky`) have verified retained provider examples, and `aurora` has a retained **expired** provider snapshot (which proves expiry suppression, not live forecasting). All remaining event classes are **explicitly incomplete / simulation-only** for live provider data. No simulated winner is promoted for release, and **zero calibrated trip-success probability claims** are made (`probability_claim_status: "uncalibrated-withheld"`).

---

## 1. Quick-start: launch Avalon offline and inspect the main app

Start the existing Avalon app on loopback with zero outbound provider calls:

```sh
# Standard Avalon launcher (reads local retained basemaps & forecast cache if present)
python3 poc/map/run.py
# Open http://127.0.0.1:8000/avalon

# Fully offline source-free fallback mode
# Open http://127.0.0.1:8000/?offline=1
```

For full Python codec support (`POST /avalon/trip-v4`, `v4_replay --require-retained`, and `m6_trip_verification --require-retained`), run with the offline `uv` environment containing `fastapi`, `httpx`, `numpy`, `uvicorn`, `numcodecs`, `blosc2`, `eccodes`, and `google-crc32c`.

All timestamps join internally in **UTC** (RFC 3339 with explicit offset) and display in **`America/St_Johns`** (`NST` `UTC−03:30` in winter, `NDT` `UTC−02:30` in summer). Naive timestamps and ambiguous/nonexistent DST wall times fail closed with HTTP `400`.

---

## 2. Walkthrough: plan an observing trip end-to-end

### 2.1 Choose an observing event (all 10 categories)

1. Open the **Plan an observation** entry control (`#plan-entry-open`, powered by [`plan_entry.mjs`](../../../../../poc/map/server/avalon/plan_entry.mjs)) on `/avalon`.
2. Choose a time bucket (`upcoming`, `tonight`, `custom`, or explicit `pinned-replay`) and filter by category. The plan identity is frozen as a versioned `avalon-observing-plan/v1` record with a canonical SHA-256 `revision` verified identically in JavaScript ([`observing_plan.mjs`](../../../../../poc/map/server/avalon/observing_plan.mjs)) and Python (`POST /avalon/observing-plan/validate`, [`observing_plan.py`](../../../../../poc/map/server/avalon/observing_plan.py)).
3. Select your **Origin** and **Observing site** via [`plan_binding.mjs`](../../../../../poc/map/server/avalon/plan_binding.mjs):
   - Public anchors (`st-johns`, `whitbourne`) carry no private coordinates.
   - Optional **Use my location** (`#device-location-toggle`) keeps any GPS fix strictly in session memory (`avalon:locationstatus` emits zero coordinates), discards it on reload, and redacts it to `session-alias` if you opt in to save. If GPS is denied, select a public anchor or click/keyboard-pick a manual pin on the map.
4. Set your observing mode (`continuous_recording`, `scheduled_exposure`, `visual`, or `telescope`), setup time, drive cap, and return deadline. Changing any target, time, cutoff, origin, destination, or preference immediately bumps `revision` and invalidates prior Map, Compare, and Trip decisions atomically. Out-of-order responses are cancelled with `AbortController` and discarded by monotonic `requestSeq`.

How to plan each event class (and its honest current coverage status):

| Event class (`EventIndex` category) | Adapter & endpoint | How to plan & key safety/geometry rules | Verified example vs. simulation | Release status (ADR 0002) |
|---|---|---|---|---|
| **Planets** (`planets`) | [`planets_moon_adapter.py`](../../../../../poc/map/server/avalon/planets_moon_adapter.py) · `POST /avalon/events/query` | Filter `planets`; tracks preserve `n.a.` gaps without interpolating crossings (`suppressed_events`). Cross-check horizon intersection per site. | **Retained provider example:** NASA/JPL Horizons `jup365_merged` (`2027-01-10T00:00Z–05:00Z`, [`18-jupiter-track`](../../../18-jupiter-track/README.md), [M6.2.2](../../2/2/README.md)). | **Partial (provider example retained; lacks native `expires_utc`, so requires explicit policy expiry or stays `stale`)** |
| **Moon / dark sky & general stargazing** (`moon_dark_sky`) | [`planets_moon_adapter.py`](../../../../../poc/map/server/avalon/planets_moon_adapter.py) · `POST /avalon/events/query` | Filter `moon_dark_sky`; separates civil/nautical/astronomical twilight, `dark_moonless` vs. `dark_moonlit`, and `unknown` gaps. | **Retained provider example:** NASA/JPL Horizons DE441 Sun & Moon (`2026-12-23T00:00Z–03:00Z`, expires `2026-12-29T18:11:12Z`, verified in [M6.7.1](../1/README.md) & [M6.2.2](../../2/2/README.md)). Full-night moonless fixture is `simulation`. | **Retained example verified** (full-night moonless twilight fixture remains `simulation`) |
| **Solar & lunar eclipses** (`eclipse`) | [`eclipse_adapter.py`](../../../../../poc/map/server/avalon/eclipse_adapter.py) · `POST /avalon/events/query` | Filter `eclipse`; solar outputs attach mandatory NASA `ISO 12312-2` `safety_notice` and strip `C2`/`C3`/totality from partial sites. Lunar eclipses clip visibility at site-local moonset/moonrise while keeping post-moonset contacts verbatim (`0.01 s`). Distant eclipses (`2027-08-02`) stay `geometry-only` (`0` weather fetches). | **Simulation-only:** Synthetic `2026-08-12` solar, `2027-02-20` lunar, and distant `2027-08-02` geometry ([M6.2.3](../../2/3/README.md), [M6.7.1](../1/README.md)). | **Incomplete — live NASA GSFC / USNO / SVS capture gate OPEN** |
| **Meteor showers** (`meteor_shower`) | [`shower_deepsky_adapter.py`](../../../../../poc/map/server/avalon/shower_deepsky_adapter.py) · `POST /avalon/events/query` | Filter `meteor_shower`; midnight-crossing showers keep one stable `event_id`. Nominal ZHR is labeled `uncalibrated_reference_only` (`zhr_is_guaranteed_rate: false`), never a predicted rate. | **Simulation-only:** Synthetic Ursids fixture and `source-imo/fixture.json` ([M6.2.4](../../2/4/README.md)). | **Incomplete — live IMO capture gate OPEN** |
| **Deep sky** (`deep_sky`) | [`shower_deepsky_adapter.py`](../../../../../poc/map/server/avalon/shower_deepsky_adapter.py) · `POST /avalon/events/query` | Filter `deep_sky`; computes Moon angular separation from contemporaneous same-site eligible Moon tracks (`unknown` if Moon track missing/expired). | **Partial:** Static J2000 literature reference (`M31`, `M42`, `M45`, `NGC 7000`) paired with **retained** Dec 23 DE441 Moon; `source-simbad/fixture.json` is `simulation` ([M6.2.4](../../2/4/README.md)). | **Incomplete — live SIMBAD TAP capture gate OPEN** |
| **Custom coordinates** (`custom`) | [`shower_deepsky_adapter.py`](../../../../../poc/map/server/avalon/shower_deepsky_adapter.py) · `POST /avalon/events/query` | Enter RA `[0, 360)`, Dec `[-90, +90]`, explicit epoch (`J2000`/`ICRS`), and field extent. Rejects private observer coordinate keys (`lat`, `lon`, `gps`, etc.). | **Simulation / contract verified** ([M6.2.4](../../2/4/README.md)). | **Incomplete — depends on live ephemeris/horizon/weather layers** |
| **Comets** (`comet`) | [`transient_events_adapter.py`](../../../../../poc/map/server/avalon/transient_events_adapter.py) · `POST /avalon/events/query` | Filter `comet`; enforces 30-day orbital-epoch cap, coma/tail metadata, and explicit `covered_site_ids` footprint checks. | **Simulation-only:** `synthetic-comet-c2026-a1` and `source-mpc/fixture.json` ([M6.2.5](../../2/5/README.md)). | **Incomplete — live MPC/Horizons comet capture gate OPEN** |
| **Occultations** (`occultation`) | [`transient_events_adapter.py`](../../../../../poc/map/server/avalon/transient_events_adapter.py) · `POST /avalon/events/query` | Filter `occultation`; enforces 14-day orbital-epoch cap, retains sub-second `D`/`R`/`MID` precision, isolates outside-path sites, and excludes observation reports from predictions. | **Simulation-only:** `synthetic-occult-star-2026-12-24` (`st-johns` only) and `source-occult/fixture.json` ([M6.2.5](../../2/5/README.md)). | **Incomplete — live OccultWatcher/IOTA/Gaia capture gate OPEN** |
| **Illuminated satellite passes** (`satellite_pass`) | [`transient_events_adapter.py`](../../../../../poc/map/server/avalon/transient_events_adapter.py) · `POST /avalon/events/query` | Filter `satellite_pass`; enforces 24-hour orbital-epoch cap, preserves 6+ digit `NORAD_CAT_ID` (rejects legacy 5-digit TLE overflow), clips at Earth shadow entry, keeps `dark_pass` distinct from `unknown`. | **Simulation-only:** `synthetic-pass-100123-2026-12-24` (`st-johns` only) and `source-celestrak/fixture.json` ([M6.2.5](../../2/5/README.md)). | **Incomplete — live CelesTrak OMM propagation gate OPEN** |
| **Aurora** (`aurora`) | [`aurora_adapter.py`](../../../../../poc/map/server/avalon/aurora_adapter.py) · `POST /avalon/events/query` | Filter `aurora`; enforces `arrival_plus_setup_utc <= forecast_target_utc`, distinguishes `native_zero` (`0`) from `missing`/`stale`/`expired` (`None`), projects `110 km` green and `250 km` red heights, and suppresses expired overlays (`0` draw calls). | **Retained expired snapshot:** NOAA/NWS SWPC OVATION `retained-fec77a8cf7e4` (obs `2026-12-22T15:03:00Z`, expired `2026-12-23T15:09:42Z`, verified in [M6.7.1](../1/README.md) & [M6.2.6](../../2/6/README.md)). Dynamic replay fixture is `simulation`. | **Incomplete — live OVATION capture, `release_utc`, `driver_mode`, and quality-flag gates OPEN** |

### 2.2 Refresh weather only for the selected plan

1. Query `POST /avalon/weather/check-schedule` (backed by [`weather_check_schedule.py`](../../../../../poc/map/server/avalon/weather_check_schedule.py), [M6.3.4](../../3/4/README.md)) for the selected plan window:
   - **Distant events** (for example, the `2027-08-02` solar eclipse checked on `2026-12-23T21:00Z`) return `state: "distant"` / `"offline"`, `download_permitted: false`, `network_fetches: 0`, `invented_weather: false`, and an exact **`next_useful_check_utc` / `America/St_Johns`** entry timestamp (`2027-07-18T09:00:00Z` / `2027-07-18T06:30:00-02:30 NDT`). The map timeline stays in `geometry-only` mode with zero clamping to nearer forecasts.
   - **Overlapping / in-range events** route refresh requests through **one private SQLite WAL store** (`0o700` dir, `0o600` file, [`provider_cache_policy.py`](../../../../../poc/map/server/avalon/provider_cache_policy.py), [M6.3.1](../../3/1/README.md)) with single-flight deduplication and repeat-read reuse (`network_fetches: 0`).
2. Inspect coverage and refresh status via:
   - `GET /avalon/provider-cache/policy` (cost ceiling, default `$0` USD / max `$20` M6 cap, pre-network admission gate)
   - `GET /avalon/wn3/refresh/status` ([`wn3_refresh.py`](../../../../../poc/map/server/avalon/wn3_refresh.py), native 64-member identity & exact `Fraction` `missing_mass`, no mean substitution)
   - `GET /avalon/hrdps/layers` ([`hrdps_refresh.py`](../../../../../poc/map/server/avalon/hrdps_refresh.py), cycle rollover, lead `48`/`49` boundary guard, monotonic precipitation reset guard)
3. **Never silent fallback:** Missing cache entries show `Missing cache entry on warm offline replay` / `unavailable`; stale or expired newer revisions show `Expired local cache entry (stale snapshot)` / `expired` and **never** fall back to an older valid revision or a synthetic fixture.

### 2.3 Compare candidate sites, road routes, and viewing directions

1. **`POST /avalon/sites/shortlist`** ([`site_shortlist.py`](../../../../../poc/map/server/avalon/site_shortlist.py)): Separates `eligible`, `excluded`, and `unresolved` candidates with cutoff-frozen access checks. Public anchors with unverified nighttime permissions stay `unresolved` (`unknown`) — darkness never proves access.
2. **`POST /avalon/routes/round-trip`** ([`local_routing.py`](../../../../../poc/map/server/avalon/local_routing.py)): Evaluates directed outbound and return road-graph legs (`#738` OSRM: outbound `4179.7 s / 89.8 km`, return `4112.2 s / 88.6 km`) against drive caps and return deadlines. Missing polyline geometry (`overview=false`) renders **0** `<polyline>` elements (`straight_line_fallback_used: false`).
3. **`POST /avalon/sites/viewing-direction`** ([`site_viewing_direction.py`](../../../../../poc/map/server/avalon/site_viewing_direction.py)): Splits viewing windows into `clear`, `obstructed`, and `unknown` segments from terrain, buildings, and directional lighting. Missing HRDEM terrain keeps the site `unknown` (`clear_intervals: []`).
4. **Design A Map overlay** ([`site_alternatives.mjs`](../../../../../poc/map/server/avalon/site_alternatives.mjs) + [`event_timeline_bridge.mjs`](../../../../../poc/map/server/avalon/event_timeline_bridge.mjs)): Displays origin, destination, alternatives, viewing cones, cloud legend (`0% (clear)` vs. `Missing / masked`), and the compact `#trip-map-explainer` card **with the Trip drawer closed**, synchronized to one `.clock` bar that never mutates `plan.interval`. Verified non-overlapping at both `320×680` and `1366×826` ([M6.7.2](../2/README.md)).

### 2.4 Interpret V4 uncertainty, abstention, and paired comparisons

Live decisions flow through `POST /avalon/v4/live-request` ([`v4_live_adapter.py`](../../../../../poc/map/server/avalon/v4_live_adapter.py)) → `POST /avalon/v4/live-scenarios` ([`v4_live_scenarios.py`](../../../../../poc/map/server/avalon/v4_live_scenarios.py)) → `POST /avalon/v4/event-success` ([`v4_event_success.py`](../../../../../poc/map/server/avalon/v4_event_success.py)) → `POST /avalon/v4/live-decision` ([`v4_live_decision.py`](../../../../../poc/map/server/avalon/v4_live_decision.py)), displayed in `#trip-decision-slot` (Trip view) and `#trip-map-explainer` (Design A Map view, [`trip_decision_view.mjs`](../../../../../poc/map/server/avalon/trip_decision_view.mjs)).

How to read the output honestly:

- **`action`:** `"stay"`, `"wait"`, `"drive"`, or `"abstain"`. When `action === "abstain"`, departure CTA and itinerary stay hidden, and `reasons` + `pivotal_uncertainty` explain what blocks a winner (e.g., `public_site_night_access_unknown`, `continuous_hrdem_horizon_unavailable`, `directional_optics_unresolved`, `timing_weights`, `switch_hurdle`, `sampling_error`, or `missing_mass`).
- **`paired_margins` & `margin_range`:** Exact `Fraction` utility difference bounds across all four declared path hypotheses (`stationary`, `advected`, `advected-wide`, `strips`), accounting for drive time, excess drive, regret, wait penalty, and Hoeffding sampling allowance. Dropped or corrupted hard worlds widen `missing_mass` rather than inflating the lower bound.
- **Mode separation:** A brief opening can pass `continuous_recording` while failing `scheduled_exposure`. Missing seeing/dew support sets `telescope` to `Unknown(0, 1)` without affecting `visual`.
- **Percentages are NOT trip-success probabilities:** Cloud cover (e.g. `82.775%` vs. `98.975%`, `−16.200 pp`) describes sky fraction; `42/64` describes paired-complete ensemble members; OVATION `%` describes NOAA's aurora-oval model. Every response carries `probability_claim_status: "uncalibrated-withheld"` and `silent_fallback_permitted: false`.
- **Real `live_plan` guard:** Passing a synthetic winner (`home=0, drive=1`, `evidence_kind: "simulation"`) into `POST /avalon/v4/live-decision` under `plan_mode: "live_plan"` **suppresses the winner and returns `action: "abstain"`**.

### 2.5 Save privately, recheck at departure or a legal parked stop, and delete

Managed by [`plan_persistence.mjs`](../../../../../poc/map/server/avalon/plan_persistence.mjs) + `POST /avalon/v4/recompute` ([`v4_live_recompute.py`](../../../../../poc/map/server/avalon/v4_live_recompute.py)):

1. **Opt-in save only:** Nothing is written to browser storage by default. Saving writes redacted metadata under `avalon.m6.savedPlans.v1` only after acknowledgement; raw `lat`/`lon` keys throw and write zero bytes. Reloading discards session GPS fixes and asks you to reconfirm origin.
2. **Expired reopen gate:** Reopening an expired saved plan withholds all departure advice, hides the departure CTA, invalidates `TripDecision`, and displays the next check in `America/St_Johns`.
3. **Recheck at departure (`home_departure`) or legal parked stop (`parked_stop`):**
   - `home_departure` offers `recheck`, `delayed_departure`, `stay`, and `drive`.
   - `parked_stop` offers `recheck`, `continue`, and `return`.
   - Unparked/moving states (`driving`, `unparked`, `moving`, `illegal_stop`, `shoulder`) are rejected with HTTP `400` (`unparked_en_route_recheck_forbidden`).
   - Recomputing freezes `D0` immutably (`decision_sha256`), excludes updates received after the cutoff (ADR 0001 measurability), appends hash-linked `D1`, and emits `revision_diff` explaining cutoff, snapshot, signal, action, and margin deltas.
4. **Complete deletion:** Deleting the last saved plan removes `avalon.m6.savedPlans.v1` completely from `localStorage`.

### 2.6 Fall back explicitly to the `#739` pinned M5 replay

The pinned M5 replay (`POST /avalon/trip-v4`, `#trip-v4-slot` preserved as `article.firstElementChild` in Trip view) is **never** selected implicitly:

1. In **Plan an observation**, choose `plan_kind: "pinned-replay"` and check the explicit **#739 pinned replay opt-in** box (API equivalent: `replay_ref: {issue: 739, explicit_selection: true}` sent to `POST /avalon/v4/live-request`).
2. Omitting `explicit_selection: true`, passing a wrong issue number, or mixing `replay_ref` into a `live` plan fails closed with `implicit_replay_forbidden` / HTTP `400`.
3. From the CLI, verify the retained pinned replay directly offline:

```sh
PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.avalon.v4_replay --require-retained
```

---

## 3. Clean-checkout verification evidence (`origin/master` @ `6c5837f`)

Every advertised check below was **rerun fresh from the clean checkout** (`6c5837fa4caf3d339899d8d5a7374d30e2a98888`) with **`$0.00` spend**, **0 external network requests**, and **0 provider bytes**:

### 3.1 Summary table

| Verification suite | Count / Result | Duration | Notes |
|---|---:|---:|---|
| Full M6 Python suite (22 modules) | **231 / 231 passed** (`0` skipped, `0` failed) | `8.858 s` | Covers M6.1–M6.7 contract, adapter, cache, routing, V4, and integration tests |
| `v4_replay --require-retained` | **Exit 0** | cold `372.04 ms`, warm `269.14–270.50 ms` | `immutableStores: 1`, `blockedNetworkAttempts: 0`, `providerRequests: 0`, `providerBytes: 0` |
| `m6_trip_verification --require-retained` | **Exit 0** | `< 2 s` | `immutable_stores_checked: 3`, `blocked_network_attempts: 0`, `provider_requests: 0`, `provider_bytes: 0` |
| Full M6 JS unit suite (8 modules) | **57 / 57 passed** (`0` skipped, `0` failed) | `1.216 s` | Includes cross-language SHA-256 parity and negative/race/privacy guards |
| Sequential M6 Playwright browser suites (7 modules) | **22 / 22 passed** (`0` skipped, `0` failed) | `111.724 s` | `320×680` phone & `1366×826` desktop, Design A, privacy, warm offline restart |
| Repo preflight (`tests/test_check_issue.py`) | **8 / 8 passed** (`0` failed) | `0.001 s` | Preflight guardrails intact |
| Release evidence & link checker (`test_m6_release_evidence.py`) | **4 / 4 passed** (`0` failed) | `0.015 s` | Validates all relative Markdown links (`36` docs, `0` broken), advertised routes, privacy hygiene, and ADR 0002 honesty |
| **Total core rerun** | **322 / 322 passed + 2 / 2 `--require-retained` exit 0** | — | **`$0.00` spend, `0` external requests** |

### 3.2 Per-suite Python breakdown (231 / 231 passed)

| Module | Tests | Epic / Task |
|---|---:|---|
| `test_observing_plan` | 11 | M6.1.1 ([#822](../../1/1/README.md)) |
| `test_event_index` | 11 | M6.2.1 ([#827](../../2/1/README.md)) |
| `test_planets_moon_adapter` | 8 | M6.2.2 ([#829](../../2/2/README.md)) |
| `test_eclipse_adapter` | 8 | M6.2.3 ([#830](../../2/3/README.md)) |
| `test_shower_deepsky_adapter` | 7 | M6.2.4 ([#831](../../2/4/README.md)) |
| `test_transient_events_adapter` | 17 | M6.2.5 ([#832](../../2/5/README.md)) |
| `test_aurora_adapter` | 19 | M6.2.6 ([#833](../../2/6/README.md)) |
| `test_m6_epic2_integration` | 8 | Epic M6.2 ([#818](../../2/README.md)) |
| `test_provider_cache_policy` | 11 | M6.3.1 ([#828](../../3/1/README.md)) |
| `test_wn3_refresh` | 9 | M6.3.2 ([#834](../../3/2/README.md)) |
| `test_hrdps_refresh` | 9 | M6.3.3 ([#835](../../3/3/README.md)) |
| `test_weather_check_schedule` | 9 | M6.3.4 ([#838](../../3/4/README.md)) |
| `test_m6_epic3_integration` | 7 | Epic M6.3 ([#819](../../3/README.md)) |
| `test_site_shortlist` | 12 | M6.4.1 ([#836](../../4/1/README.md)) |
| `test_local_routing` | 12 | M6.4.2 ([#839](../../4/2/README.md)) |
| `test_site_viewing_direction` | 11 | M6.4.3 ([#840](../../4/3/README.md)) |
| `test_v4_live_adapter` | 8 | M6.5.1 ([#837](../../5/1/README.md)) |
| `test_v4_live_scenarios` | 8 | M6.5.2 ([#842](../../5/2/README.md)) |
| `test_v4_event_success` | 15 | M6.5.3 ([#844](../../5/3/README.md)) |
| `test_v4_live_decision` | 14 | M6.5.4 ([#845](../../5/4/README.md)) |
| `test_v4_live_recompute` | 13 | M6.5.5 ([#846](../../5/5/README.md)) |
| `test_m6_trip_verification` | 4 | M6.7.1 ([#849](../1/README.md)) |

### 3.3 Sequential Playwright browser breakdown (22 / 22 passed)

| Browser suite | Tests | Duration | Covers |
|---|---:|---:|---|
| `test_event_timeline_bridge_browser.mjs` | 3 | `11.20 s` | Single `.clock`, distant geometry-only, expired aurora hidden (`1366px` & `320px`) |
| `test_m6_device_privacy_offline_browser.mjs` | 4 | `33.08 s` | Design A (`320px` & `1366px`), keyboard, GPS denial/mock/discard, privacy audit, warm offline restart + stale/missing gaps |
| `test_m6_trip_verification_browser.mjs` | 3 | `1.74 s` | Design A with Trip hidden, retained `−16.2 pp` trace, honest V4 `abstain`, distant eclipse, expired aurora |
| `test_plan_entry_browser.mjs` | 3 | `10.79 s` | Plan modal, explicit `#739` opt-in, `AbortController` race guard |
| `test_plan_persistence_browser.mjs` | 3 | `24.86 s` | Opt-in save, reload GPS discard, expired reopen gate, `D0 -> D1` diff, complete delete |
| `test_site_alternatives_browser.mjs` | 3 | `9.85 s` | Bounded pins, OSRM polylines (`data-straight-line="false"`), viewing cones, both basemaps |
| `test_trip_decision_view_browser.mjs` | 3 | `10.99 s` | Trip decision panel + Design A compact `#trip-map-explainer` |

### 3.4 Negative-case replay anchor (`2026-12-23T21:00:00Z`) vs. retained positive comparison (`2026-12-23T01:00:00Z`)

| Scenario | UTC / `America/St_Johns` | Evidence kind | Observed result |
|---|---|---|---|
| **Positive retained comparison** (HRDPS `00Z` + JPL DE441 + `#738` OSRM) | `2026-12-23T01:00:00Z` (`2026-12-22 21:30 NST`) | `retained` | Whitbourne `82.775%` vs. St. John's `98.975%` (`−16.200 pp`), Moon `Az 133.273° / El +63.506°` SJ (`+63.177°` WB), Sun `El −51.743°` SJ, OSRM `4179.7 s / 4112.2 s`. Cross-run HRDPS `18Z` (excluded at `20:00Z` cutoff): `82.475%` vs `82.475%` (`0.0 pp`) at `01:00Z`, `95.3%` vs `74.5%` (`−20.8 pp`) at `03:00Z`, `0.4%` vs `0.0%` at `22:00Z`. WN3 `18Z` (`42/64` paired at `01Z–02Z`, mean TCC `94.14%` SJ vs `99.04%` WB). Live V4 honestly **abstains** (see Open Gates). |
| **Negative: Dec 23 evening WN3 (`22Z–23Z`)** | `2026-12-23T22:00:00Z` (`18:30 NST`) | `retained` | `1,024` decoded values, **`0/64` paired complete exact-union members** (`missing_mass: 1.0`, `19/128` SJ & `10/128` WB eligible). |
| **Negative: Expired NOAA SWPC OVATION** | Evaluated `2026-12-23T21:00:00Z` (`17:30 NST`) | `retained` (expired `15:09:42Z`) | Loader returns `None` (`suppressed_expired`); Design A hides overlay (`0` canvas draw calls, `stale_advice_shown: false`). Fresh load keeps `native_zero: 0` distinct from missing. |
| **Negative: Distant solar eclipse (`2027-08-02`)** | Checked `2026-12-23T21:00:00Z` (`17:30 NST`) | `simulation` (`geometry-only`) | `network_fetches: 0`, `download_permitted: false`, `invented_weather: false`, `next_useful_check_utc: "2027-07-18T09:00:00Z"` (`2027-07-18T06:30:00-02:30 NDT`). |
| **Negative: Missing / stale / expired warm cache** | Stopped server & expired snapshot | Local replay | Legend displays `Missing cache entry on warm offline replay` (`404`) and `Expired local cache entry (stale snapshot)` — zero silent fixture fallback (`#850`). |
| **Negative: Synthetic winner in `live_plan`** | `2026-12-23T21:00:00Z` | `simulation` blocked | `POST /avalon/v4/live-decision` returns `status: "unavailable"`, `action: "abstain"`, `winner_site_id: null`, `demo_fallback_used: false`. |

---

## 4. Comparison vs. pinned M5 `#751` / `#739` replay

Verified identically on `6c5837f` via `v4_replay --require-retained`:

| Metric / Capability | Pinned M5 [`#751` / `#739` replay](../../../m5/v4/replay/README.md) | Integrated M6 (`origin/master` @ `6c5837f`) |
|---|---|---|
| WN3 `11Z–12Z` (leads 17–18) | `1,024` values, `116` SJ / `106` WB, `36/64` paired, `earlyPresent: 0`, `missingPresent: 0`, `eventMissingMass: 1` | **Exact parity** (`1,024`, `116/106`, `36/64`, `0`, `0`, `1`) |
| Opening reversal bounds (`#751`) | Unknown `[-1.08, 0.92]`, conditional `[0.12, 0.52]`, tie `0.54`, sampling allowance `0.13239375566353537` | **Exact parity** via `v4_live_decision.py` (`1.4e-15` pad difference only) |
| Parked-stop actions (`#751`) | `absent: return`, `late: return`, `received: continue`, `uninformative: return` | **Exact parity** via `v4_live_recompute.py` + hash-chained `D0 -> D1` `revision_diff` |
| Plan & replay isolation | Hardcoded single two-town replay | Shared `avalon-observing-plan/v1` SHA-256 `revision`; `#739` isolated behind explicit opt-in (`#trip-v4-slot` untouched as `article.firstElementChild`) |
| Event classes | Standalone M5 geometry demos | Unified `EventIndex` across all 10 categories with cutoff freeze & gap suppression |
| Weather refresh & cost gate | Manual M4 cache scripts | Shared private WAL DB (`0o700`/`0o600`), distant `0`-fetch scheduler, `$0` default / `$20` max pre-network cap |
| Routing, access & viewing direction | Static `simulated-access.json` + summary legs | Cutoff-frozen shortlist, directed local OSRM (zero straight-line fallback), per-site terrain/lighting segments |
| Trip-hidden Map experience | Trip drawer only | Design A (`#trip-map-explainer` + pins + route + cones + cloud diff + legend) verified at `320×680` & `1366×826` |
| Privacy & offline restart | Local fixtures only | Full network/log/DOM/storage coordinate audit (`0` leaks), GPS reload discard, stopped-server warm replay, stale/missing gap display |

---

## 5. Cumulative M6 cost ledger (`$0.00 / $20.00`)

Every M6 task and epic integration ran strictly offline on local retained/synthetic inputs:

| Epic | Issues / PRs | Spend (USD) | Live provider requests | Live provider bytes |
|---|---|---:|---:|---:|
| M6.1 Plan contract & binding | `#822`, `#825`, `#826`, `#817` (PRs `#852`, `#856`, `#853`, `#870`) | `$0.00` | `0` | `0` |
| M6.2 Multi-class event discovery | `#827`, `#829`–`#833`, `#818` (PRs `#855`, `#861`, `#862`, `#866`, `#867`, `#868`, `#873`) | `$0.00` | `0` | `0` |
| M6.3 Plan-scoped weather refresh & budget gate | `#828`, `#834`, `#835`, `#838`, `#819` (PRs `#854`, `#859`, `#860`, `#865`, `#875`) | `$0.00` | `0` | `0` |
| M6.4 Sites, routing & viewing directions | `#836`, `#839`, `#840`, `#841`, `#820` (PRs `#858`, `#863`, `#864`, `#871`, `#876`) | `$0.00` | `0` | `0` |
| M6.5 Live V4 engine & recomputation | `#837`, `#842`, `#844`, `#845`, `#846` (PRs `#857`, `#869`, `#874`, `#877`, `#878`) | `$0.00` | `0` | `0` |
| M6.6 Main-app Design A integration & persistence | `#843`, `#847`, `#848`, `#823` (PRs `#872`, `#879`, `#880`, `#882`) | `$0.00` | `0` | `0` |
| M6.7 End-to-end verification & release evidence | `#849`, `#850`, `#851` (PRs `#881`, `#883`, this PR) | `$0.00` | `0` | `0` |
| **Total** | **28 M6 work packages + 5 epic integration suites + M6.7 release index** | **`$0.00 / $20.00`** | **`0`** | **`0`** |

*(Pre-M6 retained captures used read-only here — M3 HRDPS `00Z`, M4 HRDPS `18Z`, M4 JPL DE441, M4 SWPC OVATION, M5 WN3 `18Z`, `#738` OSM/OSRM — are documented in their respective M3/M4/M5 reports and incurred zero new spend in M6.)*

---

## 6. Open release gates (MUST remain open per ADR 0002)

These gates are **NOT** satisfied by simulations, fixtures, or working UI controls and remain explicitly open for release review:

1. **Verified public-site night access:** Built-in public anchors (`st-johns`, `whitbourne`) remain `access_status: "unknown"`. Automated live drive recommendations stay blocked (`action: "abstain"`) until dated legal night-access evidence exists.
2. **Continuous HRDEM horizon profiles & surveyed building obstacles:** Missing from retained local stores; site viewing-direction clearance stays `unknown`.
3. **Local OSRM polyline geometry (`#738` `overview=false`):** Summary reference lacks full road polylines (`geometry_status: "unavailable_in_summary_reference"`). Retained map polylines require a local OSRM export with full geometry outside Git (private endpoints redacted).
4. **Live provider captures for incomplete event classes:** NASA GSFC/USNO/SVS (`eclipse`), IMO (`meteor_shower`), live SIMBAD TAP (`deep_sky`), MPC/Horizons (`comet`), OccultWatcher/IOTA/Gaia (`occultation`), CelesTrak OMM + propagator (`satellite_pass`), and fresh NOAA SWPC OVATION (`aurora`, including `release_utc`, `driver_mode`, and quality flags).
5. **Live WeatherNext 3 & HRDPS transport wiring:** Live GCS Zarr/Blosc/CRC32C streaming and live ECCC `dd.weather.gc.ca` GRIB2 transport (including `LCDC`/`MCDC`/`HCDC` cloud layers; retained M5 `18Z` contains `TCDC` only) remain separate approved work.
6. **Directional event optics & motion evidence:** Unresolved across all four V4 path models (`eventMissingMass: 1` on `#751`).
7. **Planets native expiry metadata:** Retained `jup365_merged` (`docs/experiments/18-jupiter-track/`) lacks provider `expires_utc` and stays `stale` unless a caller asserts policy expiry.
8. **Minor pre-existing UI/runtime notes:**
   - `site_alternatives.mjs`: `sector_profile[]` uses `effective_upper_deg > 15` heuristic when `sec.status` is absent (exact `segments[]` stays track-relative).
   - `320px` duplicate Whitbourne coordinate pin label overlap between base `.pin` and interactive `.alt-pin` (both remain keyboard/list reachable).
   - Benign `ResourceWarning: unclosed database` warnings from `m4/wn3/expanded.py` / `m4/sky` during test runs.
   - `#captures` source-age readout requires a loaded `/timeline` forecast store.
   - `POST /avalon/trip-v4` requires the `uv` environment with `numpy` (lighter M4 `.venv` lacks `numpy`).
9. **Optional research per ADR 0002 (NOT a release blocker):** Forecast-to-observation field verification, paired observing nights, and calibrated trip-success probability models remain optional future research (`probability_claim_status: "uncalibrated-withheld"`).

---

## 7. Exact clean-checkout reproduction commands

Run from the repository root (`$0.00` spend, offline/local only):

```sh
# 1. Full M6 Python suite (22 modules, 231 tests)
PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest -v \
  poc.map.server.avalon.test_observing_plan \
  poc.map.server.avalon.test_event_index \
  poc.map.server.avalon.test_planets_moon_adapter \
  poc.map.server.avalon.test_eclipse_adapter \
  poc.map.server.avalon.test_shower_deepsky_adapter \
  poc.map.server.avalon.test_transient_events_adapter \
  poc.map.server.avalon.test_aurora_adapter \
  poc.map.server.avalon.test_provider_cache_policy \
  poc.map.server.avalon.test_wn3_refresh \
  poc.map.server.avalon.test_hrdps_refresh \
  poc.map.server.avalon.test_weather_check_schedule \
  poc.map.server.avalon.test_site_shortlist \
  poc.map.server.avalon.test_local_routing \
  poc.map.server.avalon.test_site_viewing_direction \
  poc.map.server.avalon.test_v4_live_adapter \
  poc.map.server.avalon.test_v4_live_scenarios \
  poc.map.server.avalon.test_v4_event_success \
  poc.map.server.avalon.test_v4_live_decision \
  poc.map.server.avalon.test_v4_live_recompute \
  poc.map.server.avalon.test_m6_epic2_integration \
  poc.map.server.avalon.test_m6_epic3_integration \
  poc.map.server.avalon.test_m6_trip_verification

# 2. Immutable retained-store verifiers (requires local M3/M4/M5 SQLite stores)
PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.avalon.v4_replay --require-retained

PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.avalon.m6_trip_verification --require-retained

# 3. Full M6 JS unit suite (8 modules, 57 tests)
/opt/homebrew/bin/node --test --test-concurrency=1 \
  poc/map/server/avalon/test_observing_plan.mjs \
  poc/map/server/avalon/test_plan_entry.mjs \
  poc/map/server/avalon/test_plan_binding.mjs \
  poc/map/server/avalon/test_site_alternatives.mjs \
  poc/map/server/avalon/test_event_timeline_bridge.mjs \
  poc/map/server/avalon/test_trip_decision_view.mjs \
  poc/map/server/avalon/test_plan_persistence.mjs \
  poc/map/server/avalon/test_m6_epic1_integration.mjs

# 4. Sequential M6 Playwright browser suites (7 modules, 22 tests, 320px & 1366px)
/opt/homebrew/bin/node --test --test-concurrency=1 --test-timeout=60000 \
  poc/map/server/avalon/test_plan_entry_browser.mjs \
  poc/map/server/avalon/test_site_alternatives_browser.mjs \
  poc/map/server/avalon/test_event_timeline_bridge_browser.mjs \
  poc/map/server/avalon/test_trip_decision_view_browser.mjs \
  poc/map/server/avalon/test_plan_persistence_browser.mjs \
  poc/map/server/avalon/test_m6_trip_verification_browser.mjs \
  poc/map/server/avalon/test_m6_device_privacy_offline_browser.mjs

# 5. Repo preflight & M6 release-evidence regression check
python3 -B -m unittest discover -s tests -v
PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  python -B -m unittest poc.map.server.avalon.test_m6_release_evidence -v

# 6. Diff whitespace hygiene
git diff --check 6c5837fa4caf3d339899d8d5a7374d30e2a98888..HEAD
```

## Related decisions and specifications

- [ADR 0001 · Forecast availability](../../../../decisions/0001-forecast-availability.md)
- [ADR 0002 · Verify faithful provider data display](../../../../decisions/0002-provider-fidelity.md)
- [PRD 0001 · Observing trip](../../../../prd/0001-observing-trip.md)
- [RFC 0001 · Replay](../../../../rfc/0001-replay.md)
- [Pinned M5 `#751` / `#739` replay](../../../m5/v4/replay/README.md)
