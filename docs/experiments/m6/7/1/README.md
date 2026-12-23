# M6.7.1 · Verify a real observing trip and a distant event

December 23, 2026 · [Issue #849](https://github.com/TusharSariya/advancedWeather/issues/849) · [Parent #824](https://github.com/TusharSariya/advancedWeather/issues/824) · Upstream [#847](https://github.com/TusharSariya/advancedWeather/issues/847) · Downstream #851 (M6.7.3) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `b550d16c041355c8ef2771994e252e5efb0a734a` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 external network requests**, **0 provider bytes**, **0 blocked network attempts**, **3 immutable SQLite stores checked read-only** (`?mode=ro&immutable=1`).

## Summary

M6.7.1 verifies the full M6 observing-trip journey end-to-end in the main Avalon app from **real retained provider records** through the live M6 backend pipeline and **Design A** (`#trip-map-explainer` on the Map view with the Trip drawer hidden), alongside a **distant solar eclipse (`2027-08-02`)** and an **expired NOAA SWPC OVATION aurora layer (`swpc-ovation`)**.

Key scientific and ADR 0002 outcome:

- **One provider-backed actionable comparison is verified:** At **`2026-12-23T01:00:00Z`** (`2026-12-22T21:30:00-03:30 NST`), retained M3 ECCC HRDPS `00Z` shows **Whitbourne `82.775%` vs. St. John's `98.975%` (`−16.200 pp` total cloud)**, JPL Horizons DE441 places the **Moon high SE (`Az 133.273° / El +63.506°` at St. John's, `Az 131.665° / El +63.177°` at Whitbourne)** in deep astronomical darkness (**Sun `El −51.743° / −51.290°`**), and retained `#738` local OSM/OSRM gives **outbound `4179.7 s` (`89.8 km`) / return `4112.2 s` (`88.6 km`)**.
- **Cross-run and cross-model disagreement is preserved transparently:** The later retained M4 ECCC HRDPS `18Z` run (excluded at the `20:00Z` early cutoff!) revises `01:00Z` to **`82.475%` vs. `82.475%` (`0.0 pp`)** (with **`95.300%` vs. `74.500%` (`−20.8 pp`)** at `03:00Z` and **`0.400%` vs. `0.000%`** at `22:00Z`). Retained 64-member WeatherNext 3 (`run=2026-12-22T18:00:00Z`, also excluded at `20:00Z`) shows **`42/64` paired complete members** at `01Z–02Z` with mean TCC **`94.14%` (St. John's) vs. `99.04%` (Whitbourne)**.
- **Honest abstention — NO simulated winner substituted for release:** Because real retained captures still lack (1) verified public-site night access permission, (2) continuous HRDEM horizon clearance, and (3) directional optical/event detection evidence across all four path hypotheses, `POST /avalon/v4/live-decision` **honestly abstains** (`status: "unavailable"`, `action: "abstain"`, `winner_site_id: null`, `recommended_site_id: null`, `demo_fallback_used: false`, `probability_claim_status: "uncalibrated-withheld"`). Even when handed a synthetic `home=0, drive=1` winner under `plan_mode: "live_plan"`, the engine **suppresses the winner and abstains**.
- **Separate justified abstentions verified:** Expired NOAA SWPC OVATION (`expires=2026-12-23T15:09:42Z`), distant solar eclipse (`2027-08-02`, `geometry-only`, `0` weather fetches, next check `2027-07-18T09:00:00Z` / `06:30:00 NDT`), Dec 23 evening WN3 (`22Z–23Z`, **`0/64` paired complete members**), unknown legal access, and pinned M5 `#751` replay (`36/64` paired complete, `eventMissingMass: 1`).

## Provenance trace table

| Stage | Provider / Record | Run / Release / Valid (UTC) | Receipt / Expiry (UTC) | Local `America/St_Johns` | Evidence Kind | Verified Result |
|---|---|---|---|---|---|---|
| Weather (M3) | ECCC HRDPS 2.5 km continental (`TCDC`, cells `2552475` / `2494042`) | Run `2026-12-22T00:00:00Z`, valid `2026-12-23T01:00:00Z` | Receipt `2026-12-22T10:14:37.210127Z` | `2026-12-22 21:30 NST` | `retained` | St. John's **`98.975%`**, Whitbourne **`82.775%`**, **`−16.200 pp`**; eligible at `20:00Z` early cutoff |
| Weather (M4) | ECCC HRDPS 2.5 km full-grid GRIB2 (`TCDC`, decoded via `eccodes`) | Run `2026-12-22T18:00:00Z`, valid `01:00Z` / `03:00Z` / `22:00Z` | Receipt `2026-12-22T23:29:21Z`–`23:31:21Z`, expires `2026-12-29T23:29:20Z` | `21:30 NST` / `23:30 NST` / `Dec 23 18:30 NST` | `retained` | `01Z`: `82.475%` vs `82.475%` (`0.0 pp`); `03Z`: `95.3%` vs `74.5%` (`−20.8 pp`); `22Z`: `0.4%` vs `0.0%` (`−0.4 pp`); **excluded** at `20:00Z` early cutoff |
| Ephemeris | NASA/JPL Horizons DE441 (`planets_moon_adapter.load_retained_sun_moon_series`) | Valid `2026-12-23T01:00:00Z` | Receipt `2026-12-22T18:11:13Z`–`14Z`, expires `2026-12-29T18:11:12Z` | `2026-12-22 21:30 NST` | `retained` | Moon SJ `Az 133.273° / El +63.506°`, WB `Az 131.665° / El +63.177°`; Sun SJ `El −51.743°`, WB `El −51.290°`; eligible at `20:00Z` |
| Ensemble | Google WeatherNext 3 (`64` native members, `d17aa7059a61`) | Run `2026-12-22T18:00:00Z`, leads `7–8`, `17–18`, `28–29` | Receipt `2026-12-23T03:36:28Z`, expires `2026-12-30T03:22:10Z` | `21:30 NST` / `07:30 NST` / `18:30 NST` | `retained` | `1,024` values per window; paired complete: **`42/64`** (`01Z–02Z`), **`36/64`** (`11Z–12Z`), **`0/64`** (`22Z–23Z`); **`0`** present at `20:00Z` early cutoff or unknown revision |
| Aurora | NOAA/NWS SWPC OVATION (`aurora_adapter.load_retained_ovation_edition`) | Obs `2026-12-22T15:03:00Z`, valid `16:25:00Z` | Receipt `2026-12-22T15:09:51Z`, **expires `2026-12-23T15:09:42Z`** | Evaluated `2026-12-23 17:30 NST` | `retained` (expired) | Fresh: `native_zero` (`0` at both anchors, distinct from missing). At `2026-12-23T21:00Z`: **suppressed (`None`)**, zero stale advice |
| Routing | Local OSM/OSRM [`#738` reference](../../../m5/693-acquisition/738-routing/reference.json) | `newfoundland-and-labrador-261201.osm.pbf` (`2026-12-01T20:58:13Z`) | `POST /avalon/routes/round-trip` | Outbound `1h 10m`, return `1h 09m` | `retained` | Out `4179.7 s / 89,819.2 m`, Ret `4112.2 s / 88,619.2 m`; `geometry_status: "unavailable_in_summary_reference"`, **`0` straight-line polylines** |
| Plan & Direction | `POST /avalon/observing-plan/validate`, `/sites/shortlist`, `/sites/viewing-direction` | Window `2026-12-23T00:00Z`–`03:00Z`, cutoff `2026-12-22T20:00Z` | Live loopback API | `2026-12-22 16:30 NST` cutoff | `retained` | Plan `valid`; shortlist `unresolved` (access unknown); `silent_fallback_permitted: false` |
| V4 Decision | `POST /avalon/v4/live-decision` (`plan_mode: "live_plan"`) | Common window `2026-12-23T01:00Z`–`02:00Z` | Live loopback API | `2026-12-22 21:30–22:30 NST` | `retained` | `status: "unavailable"`, `action: "abstain"`, `winner_site_id: null`, `demo_fallback_used: false`, `probability_claim_status: "uncalibrated-withheld"` |
| Design A Map | `#trip-map-explainer` + `AvalonSiteAlternatives` + `AvalonEventBridge` | Trip drawer **hidden** (`1366×826` & `320×680`) | Live loopback Playwright | `2026-12-22 21:30 NST` | `retained` + `simulation` (distant/expired UI fixtures) | Shows `−16.2 pp`, agrees with V4 `abstain`, hides itinerary, `0` polylines, `0` external requests, `0` horizontal overflow |

Attribution: *Data Source: Environment and Climate Change Canada* (HRDPS); *NASA/JPL Horizons* (DE441); *© OpenStreetMap contributors* (`#738` OSRM); *NOAA/NWS Space Weather Prediction Center* (OVATION).

## Actionable comparison vs. justified abstentions

| Case | Outcome | Evidence & Reason |
|---|---|---|
| **Provider-backed actionable comparison** (`2026-12-23T01:00Z` / `21:30 NST`) | Human-inspectable comparison (no automated drive winner) | Retained M3 `00Z` HRDPS **`−16.2 pp`** (Whitbourne `82.775%` vs St. John's `98.975%`), JPL Moon `El +63.5°` SE in astronomical darkness, `#738` directed OSRM `4179.7 s / 4112.2 s`. Cross-checked against M4 `18Z` (`0.0 pp`) and WN3 `42/64` paired (`94.14%` vs `99.04%`). |
| **Live V4 drive recommendation** | **Justified abstention** | `public_site_night_access_unknown`, `continuous_hrdem_horizon_unavailable`, `directional_optics_unresolved`. Zero simulated winners promoted. |
| **Synthetic winner in `live_plan` mode** | **Suppressed / abstained** | Handing `home=0, drive=1` (`evidence_kind: "simulation"`) to `POST /avalon/v4/live-decision` under `plan_mode: "live_plan"` returns `status: "unavailable"`, `action: "abstain"`, `winner_site_id: null`, `has_simulation: true`. |
| **Dec 23 evening WN3 (`22Z–23Z`, leads 28–29)** | **Justified abstention** | `1,024` decoded values, **`0/64` paired complete exact-union members** (`100%` missing mass; only `19/128` St. John's and `10/128` Whitbourne town-hours pass exact union bounds). |
| **Expired NOAA SWPC OVATION** | **Justified abstention / hidden** | Expired `2026-12-23T15:09:42Z`; loader returns `None` at `2026-12-23T21:00Z`; Design A bridge sets `overlayVisible: false` with **`0` canvas draw calls** and zero stale advice. |
| **Distant solar eclipse (`2027-08-02`)** | **Geometry-only (no weather)** | `evaluateWeatherCoverageGap` returns `mode: "geometry-only"`, `weatherValidUtc: null`, `clampedToNearestForecast: false`, `fabricatedWeather: false`. `POST /avalon/weather/check-schedule` returns `network_fetches: 0`, `download_permitted: false`, `invented_weather: false`, `next_useful_check_utc: "2027-07-18T09:00:00Z"` (`2027-07-18T06:30:00-02:30 NDT`). |

## Comparison vs. pinned M5 `#751` replay

| Check | Pinned M5 [`#751` replay](../../../m5/v4/replay/README.md) | M6.7.1 (`#849`) end-to-end verification |
|---|---|---|
| WN3 `11Z–12Z` (leads 17–18) | `1,024` values, `36/64` paired, `116/106` eligible, `eventMissingMass: 1` | **Exact match** (`1,024`, `36/64`, `116/106`, `eventMissingMass: 1`) |
| WN3 `01Z–02Z` & `22Z–23Z` | Not audited in `#751` | Added: **`42/64`** (`01Z–02Z` HRDPS/JPL overlap) & **`0/64`** (`22Z–23Z` negative window) |
| M3 `00Z` vs M4 `18Z` HRDPS | Separate M3 walkthrough only | Both decoded read-only and tested against `20:00Z` early cutoff freeze |
| JPL Horizons DE441 Sun/Moon | Not in `#751` replay | Loaded through `planets_moon_adapter` with verified Az/El & expiry |
| Distant eclipse & expired aurora | Not in `#751` replay | Verified `geometry-only` (`0` fetches) and expired OVATION suppression (`0` draw calls) |
| Design A with Trip hidden | Trip drawer only | Verified `#trip-map-explainer` visible on Map view at `1366×826` and `320×680`, agreeing with live V4 `abstain` |
| Negative guards | 6 request/CORS/size checks | Expanded to also enforce `live_decision` private-coordinate `400` and `live_plan` simulation-winner suppression |

## New files

- [`m6_trip_verification.py`](../../../../../poc/map/server/avalon/m6_trip_verification.py): Offline verifier running strictly read-only under `v4_replay.local_guard()` with `--require-retained` support and clean aggregate JSON output.
- [`test_m6_trip_verification.py`](../../../../../poc/map/server/avalon/test_m6_trip_verification.py): CI-safe self-contained tests plus retained-cache parity tests (explicitly skipped when local stores are absent — never silently replaced with fixtures).
- [`test_m6_trip_verification_browser.mjs`](../../../../../poc/map/server/avalon/test_m6_trip_verification_browser.mjs): Offline Playwright verification of Design A with Trip hidden at `1366×826` and `320×680`.

No production Avalon files were modified.

## Verification results

| Command | Result |
|---|---|
| `uv run --offline ... python -B -m poc.map.server.avalon.m6_trip_verification --require-retained` | **Exit 0**, `immutable_stores_checked: 3`, `blocked_network_attempts: 0`, `provider_requests: 0`, `provider_bytes: 0` |
| `uv run --offline ... python -B -m unittest poc.map.server.avalon.test_m6_trip_verification -v` | **4 / 4 passed** (3 self-contained + 1 full immutable retained trace) |
| `uv run --offline ... python -B -m poc.map.server.avalon.v4_replay --require-retained` | **Exit 0**, `pairedMembers: 36`, `nativeValues: 1024`, `immutableStores: 1`, `blockedNetworkAttempts: 0`, `coldMs: 428.77` |
| `/opt/homebrew/bin/node --test poc/map/server/avalon/test_m6_trip_verification_browser.mjs` | **3 / 3 passed** (`1366px` & `320px`, `0` external requests, `0` page errors) |
| Upstream Design A browser regression suites (`test_trip_decision_view_browser`, `test_site_alternatives_browser`, `test_event_timeline_bridge_browser`, `test_plan_entry_browser`) | **12 / 12 passed** (`13.63 s`, `1366px` & `320px`, `0` external requests, `0` page errors) |

## Limitations and open release gates (ADR 0002)

1. **Public site legal night access:** Remains `unknown` for St. John's and Whitbourne public anchors; no automated drive winner may be claimed without dated verified access.
2. **Continuous HRDEM horizon profile:** Missing from retained stores; viewing-direction clearance stays explicitly `unknown`.
3. **Local OSRM polyline geometry:** `#738` reference JSON used `overview=false` (`geometry_status: "unavailable_in_summary_reference"`); zero straight-line substitutes are rendered.
4. **Directional event optics & motion evidence:** Unresolved across all four default V4 path models (`eventMissingMass: 1`).
5. **Design A eclipse & aurora browser check scope:** The browser test exercises `BRIDGE_EVENT_FIXTURES` for distant `2027-08-02` eclipse geometry (`simulation`) and expired `swpc-ovation` (`retained` expired test record), while the Python verifier exercises the real retained `m4-cache.sqlite` `swpc-ovation` record via `aurora_adapter.load_retained_ovation_edition`.
6. **Optional research per ADR 0002:** Forecast-to-observation verification and trip-outcome calibration remain optional research and are not claimed (`probability_claim_status: "uncalibrated-withheld"`).
7. **Pre-existing observation:** During one concurrent run, macOS bumped `st_ctime_ns` on `m4-cache.sqlite` while `st_ino`, `st_size`, `st_mtime_ns`, and `st_mode` remained unchanged; isolated reruns pass `local_guard()` cleanly with zero changes across all three immutable stores. Also note benign `ResourceWarning: unclosed database` warnings from `m4/wn3/expanded.py`.

## Handoff notes for M6.7.3 (`#851`)

- Reuse `m6_trip_verification.py --require-retained`, `test_m6_trip_verification.py`, and `test_m6_trip_verification_browser.mjs` as the combined acceptance gate before closing `#824` / releasing M6.
- Confirm the five open release gates listed above are explicitly reported as open (or separately closed with real dated evidence) — **never** close a release gate using simulated fixtures.

## Reproduction commands

Run from the repository root with local retained stores and pre-cached dependencies:

```sh
# 1. Full immutable read-only M6.7.1 verifier (requires retained M3/M4/M5 stores)
PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.avalon.m6_trip_verification --require-retained

# 2. Python regression suite (self-contained + retained parity)
PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest poc.map.server.avalon.test_m6_trip_verification -v

# 3. Pinned M5 #751 replay parity check
PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.avalon.v4_replay --require-retained

# 4. Offline Playwright Design A browser verification (1366px & 320px)
/opt/homebrew/bin/node --test poc/map/server/avalon/test_m6_trip_verification_browser.mjs

# 5. Upstream Design A browser regression suites
/opt/homebrew/bin/node --test \
  poc/map/server/avalon/test_trip_decision_view_browser.mjs \
  poc/map/server/avalon/test_site_alternatives_browser.mjs \
  poc/map/server/avalon/test_event_timeline_bridge_browser.mjs \
  poc/map/server/avalon/test_plan_entry_browser.mjs

# 6. Whitespace check
git diff --check b550d16c041355c8ef2771994e252e5efb0a734a..HEAD
```
