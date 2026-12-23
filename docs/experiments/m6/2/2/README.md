# M6.2.2 · Find planets, Moon phases and dark observing windows

December 23, 2026 · [Issue #829](https://github.com/TusharSariya/advancedWeather/issues/829) · [Parent #818](https://github.com/TusharSariya/advancedWeather/issues/818) · [Upstream M6.2.1 (#827)](../1/README.md) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `e4fe953eac2f1e4f87eb85c7d56670ce2fe25039` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.2.2 extends the retained NASA/JPL Horizons and Sun/Moon adapters into a gap-safe `EventAdapter` plugin ([`planets_moon_adapter.py`](../../../../../poc/map/server/avalon/planets_moon_adapter.py)) for [`event_index.py`](../../../../../poc/map/server/avalon/event_index.py) covering categories `planets` and `moon_dark_sky` (including general moonless astronomical-darkness stargazing windows).

It provides:
- Strict NASA/JPL Horizons API v1.x JSON parsing (`parse_horizons_ephemeris`), preserving `n.a.` / missing rows without interpolating.
- Gap-safe track segmentation (`segment_ephemeris_track`) that splits tracks whenever spacing exceeds `max_gap_seconds` and explicitly marks leading, interior, trailing, and empty missing intervals as `unavailable` / `unknown`.
- Segment-local rise, meridian transit (south `180°` / north `0°`), set, and peak-sample computation (`compute_rise_transit_set`) with `suppressed_events` whenever a crossing could fall inside a missing interval.
- Sun twilight intervals (`0°`, `-6°` civil, `-12°` nautical, `-18°` astronomical) and dawn/dusk crossings (`compute_twilight_windows`), Moon phase / illuminated fraction / waxing-waning trend / moonlight intervals (`compute_moon_phase_and_moonlight`), and combined dark-sky stargazing windows (`compute_dark_sky_windows`) distinguishing `dark_moonless` from `dark_moonlit` and `unknown`.
- A gap-safe wrapper (`gap_safe_site_visibility`) invoking `event_index.intersect_site_horizon` per contiguous segment so terrain visibility never bridges a missing ephemeris interval.
- Offline retained loaders (`load_retained_jupiter_series`, `load_retained_sun_moon_series`, `build_retained_planets_moon_adapter`, `register_planets_moon_adapter`) with zero silent fixture fallback.

## Artifacts

- Plugin & geometry module: [`poc/map/server/avalon/planets_moon_adapter.py`](../../../../../poc/map/server/avalon/planets_moon_adapter.py)
- Minimal opt-in registration hook in [`poc/map/server/avalon/event_index.py`](../../../../../poc/map/server/avalon/event_index.py) (`default_event_index(*, extra_adapters=())`, default behaviour unchanged)
- Deterministic offline regression suite: [`poc/map/server/avalon/test_planets_moon_adapter.py`](../../../../../poc/map/server/avalon/test_planets_moon_adapter.py)

## Inputs and dated provenance

| Dataset | `evidence_kind` | Source / Edition | Window (UTC) | Provenance timestamps |
|---|---|---|---|---|
| Jupiter at St. John's & Whitbourne (`st-johns`, `whitbourne`) | `retained` | [`docs/experiments/18-jupiter-track/`](../../../18-jupiter-track/README.md) · NASA/JPL Horizons API v1.2, `jup365_merged`, DE441 lunar interferer, `eop.261218.p270316` | `2027-01-10T00:00:00Z`–`05:00:00Z` (30-min cadence, 11 samples/site) | `received_utc`: `2026-12-21T18:19:34.656228Z`, `release_utc`: `null`, `expires_utc`: `null` (honestly `stale` unless caller asserts policy expiry) |
| Sun & Moon at St. John's & Whitbourne | `retained` | Read-only local M4 cache via `m4.sky.sample` ([`m4/sky`](../../../m4/sky/README.md)) · NASA/JPL Horizons API v1.2, `DE441` | `2026-12-23T00:00:00Z`–`03:00:00Z` (hourly, 4 samples/site/body) | `received_utc`: `2026-12-22T18:11:13.522452Z`–`14.868554Z`, `release_utc`: `null`, `expires_utc`: `2026-12-29T18:11:12.862712Z` |
| Full-night twilight & moonless dark-sky fixture | `simulation` | Synthetic unit-test series in `test_planets_moon_adapter.py` | `2026-12-23T20:00:00Z`–`2026-12-24T12:00:00Z` (hourly, crosses local midnight) | `received_utc`: `2026-12-23T19:00:00Z`, `expires_utc`: `2026-12-30T00:00:00Z` |
| Negative-case replay cutoff | n/a | Issue #829 / ADR 0001 | `decision_cutoff_utc = 2026-12-23T21:00:00Z` | Used for out-of-window `coverage_missing`, late-receipt exclusion, stale/expired, and gap-suppression checks |

No private coordinates, raw provider payloads, API keys, or personal routes were added to version control.

## Results

### 1. Retained #18 Jupiter sample reproduced (two sites)

All 22 rows in [`tracks.csv`](../../../18-jupiter-track/tracks.csv) match `parse_horizons_ephemeris()` output within `1e-9°`.

| Site | UTC | `America/St_Johns` | Azimuth (°) | Compass | Altitude (°) |
|---|---|---|---:|---|---:|
| `st-johns` | `2027-01-10T01:30:00Z` | `2027-01-09T22:00:00-03:30` | 95.842 | E | 24.141 |
| `st-johns` | `2027-01-10T02:00:00Z` | `2027-01-09T22:30:00-03:30` | 101.787 | E | 29.156 |
| `st-johns` | `2027-01-10T02:30:00Z` | `2027-01-09T23:00:00-03:30` | 108.148 | E | 34.059 |
| `st-johns` | `2027-01-10T04:00:00Z` | `2027-01-10T00:30:00-03:30` | 131.416 | SE | 47.271 |
| `whitbourne` | `2027-01-10T01:30:00Z` | `2027-01-09T22:00:00-03:30` | 95.137 | E | 23.589 |
| `whitbourne` | `2027-01-10T02:00:00Z` | `2027-01-09T22:30:00-03:30` | 101.030 | E | 28.627 |
| `whitbourne` | `2027-01-10T02:30:00Z` | `2027-01-09T23:00:00-03:30` | 107.324 | E | 33.561 |
| `whitbourne` | `2027-01-10T04:00:00Z` | `2027-01-10T00:30:00-03:30` | 130.283 | SE | 46.933 |

- Window crosses local midnight (`2027-01-09T20:30:00-03:30` to `2027-01-10T01:30:00-03:30`).
- Highest sampled altitude (`53.571°` St. John's, `53.423°` Whitbourne at `05:00Z`) is flagged `support: "sampled-max"`, `is_bracketed_local_max: false` because it sits at the window boundary.
- Without a caller-supplied expiry policy, `EventIndex.query()` reports `status: "stale"` (`missing_expires`). With an explicit policy expiry (`2027-01-11T00:00:00Z`, noted in `attribution_note`), it reports `status: "ok"`, then flips to `status: "expired"` at `as_of_utc = 2027-01-12T00:00:00Z`.
- [`reversed.json`](../../../18-jupiter-track/reversed.json) is rejected by `parse_horizons_ephemeris()` with `horizons_site_mismatch`.

### 2. Second real dated sample (`2026-12-23T00:00Z`–`03:00Z`, retained DE441)

Probed against the real read-only local M4 cache (and tested deterministically offline in `test_planets_moon_adapter.py` using mocked Horizons envelopes matching the verified DE441 values so CI does not depend on `~/.local/state/`):

- `EventIndex.query()` at `decision_cutoff_utc = 2026-12-23T01:00:00Z`, `as_of_utc = 2026-12-23T21:00:00Z` returns `status: "ok"` with 3 events: `avalon-planets-moon:sun:2026-12-23`, `avalon-planets-moon:moon:2026-12-23`, and `avalon-planets-moon:dark-sky:2026-12-23`.
- **Moon south meridian transit (`180°`, `segment-linear-interpolation`):**
  - St. John's: `2026-12-23T02:28:23.173799Z` (`2026-12-22T22:58:23.173799-03:30` NST), altitude `68.753°`.
  - Whitbourne: `2026-12-23T02:31:45.315755Z` (`2026-12-22T23:01:45.315755-03:30` NST), altitude `68.89°` (3 min 22 s later, consistent with the `0.84°` east–west separation).
- **Moon phase & illumination (`topocentric-sun-moon-elongation`):**
  - St. John's: `98.22%`–`98.49%` (`0.98217`–`0.98489`), `trend: "waxing"`, `dominant_phase_name: "waxing_gibbous"`.
  - Whitbourne: `98.22%`–`98.49%` (`0.98219`–`0.98490`), `trend: "waxing"`, `dominant_phase_name: "waxing_gibbous"`.
- **Dark-sky classification:** Sun remains below `-18°` and Moon remains above `0°` across all 3 hours, so both sites report `dark_moonlit = 10,800 s`, `dark_moonless = 0 s`, `unknown = 0 s`, `probability_claim_status: "none"`.
- At `as_of_utc = 2026-12-30T00:00:00Z` (past `2026-12-29T18:11:12.862712Z` expiry), status flips to `expired` with 0 eligible events.
- At `decision_cutoff_utc = 2026-12-22T18:00:00Z` (before `18:11Z` receipt), both source series are excluded (`late_excluded_count = 2`).

### 3. Simulated full-night twilight & moonless stargazing (`evidence_kind: "simulation"`)

Using clearly labeled synthetic data (`2026-12-23T20:00:00Z`–`2026-12-24T12:00:00Z`), `compute_dark_sky_windows()` emits all 8 twilight crossings (`sunset`, `civil_dusk`, `nautical_dusk`, `astronomical_dusk`, `astronomical_dawn`, `nautical_dawn`, `civil_dawn`, `sunrise`) and 1 `general_stargazing_moonless_dark` window crossing local midnight (`2026-12-23` → `2026-12-24`, `> 25,000 s`). Querying with `evidence_kinds=("provider",)` returns `coverage_missing` (no silent fallback to simulation).

### 4. Gap-suppression verification (no interpolation across missing intervals)

| Scenario | Verified outcome |
|---|---|
| Planet missing 2 interior steps spanning rise & south transit (`01:00Z`–`04:00Z`) | `has_gaps: true`, `segment_count: 2`, `rises: []`, `transits: []`, explicit `unknown` gap `01:00Z`–`04:00Z`, `suppressed_events` includes `rise`, `transit`, `interval_unknown` |
| Horizons `n.a.` row in CSV table | Preserved in `missing_rows`; track splits into 2 segments with explicit `unknown` gap (`00:00Z`–`02:00Z`) |
| Sun missing steps spanning nautical & astronomical dusk (`21:00Z`–`00:00Z`) | Neither `nautical_dusk` nor `astronomical_dusk` is interpolated; both appear in `suppressed_crossings`; interval marked `band: "unknown"`, `status: "unavailable"` |
| Moon phase at missing Sun timestamps | `status: "unavailable"`, `illumination_fraction: null`, `phase_name: "unknown"`, `phase_summary.status: "partial"` |
| Dark-sky window during missing Sun interval | Entire `21:00Z`–`00:00Z` kept `unknown` (split at `23:30Z` moonset to preserve `moon_state`: `moonlit` then `moon_below_horizon`; total `unknown = 10,800 s`) |
| `gap_safe_site_visibility()` with known horizon + gapped track | Visibility splits into 2 intervals (`00:00Z`–`01:00Z` and `03:00Z`–`04:00Z`), `visibility_status: "partial"`, explicit `unknown_intervals: [01:00Z..03:00Z]` |
| Leading / trailing / empty window gaps | Emitted explicitly with `kind: "leading" | "trailing" | "empty"`, `coverage_status: "partial" | "unavailable"` |
| Late Sun receipt (`21:30Z > cutoff 21:00Z`) | Excluded before cross-body synthesis; earlier Moon phase stays `unknown`, dark-sky reports `missing_sun_series`, `late_excluded_count = 1` |
| Missing local M4 cache | `load_retained_sun_moon_series()` returns `[]` and `"unavailable"` status; `EventIndex` returns `coverage_missing` (zero silent fixture fallback) |

## Comparison vs. pinned M5 replay (`#739`) and M6.2.1 (`#827`)

| Aspect | Pinned M5 (`event_catalogue.py` / `#739`) | M6.2.1 (`event_index.py` / `#827`) | M6.2.2 (`planets_moon_adapter.py` / `#829`) |
|---|---|---|---|
| Planets & Sun/Moon coverage | Single-instant `sky_track` lookup; Jupiter `reference` only | Bundled `BundledHorizonsAdapter` raw bearings only | `EventAdapter` plugin adding rise/transit/set, twilight bands, Moon phase/illumination, moonlight, and dark-sky stargazing windows |
| Missing interval handling | Rejects non-sample instant; no track gap segmentation | `intersect_site_horizon` skips `unknown` horizon sectors but does not detect time gaps | Detects leading/interior/trailing/empty time gaps exceeding `max_gap_seconds`, suppresses ALL interpolation across gaps, and logs `suppressed_events` / `suppressed_crossings` |
| Cross-body ADR 0001 isolation | Separate single-body queries | Separate editions | Gates Sun+Moon phase & dark-sky synthesis on `decision_cutoff_utc` and same-site matching |
| Evidence mixing & fallback | Separate `reference` / `replay` flags | `evidence_kind` per edition | Enforces single `evidence_kind` per adapter instance; rejects mixed kinds and silent fallbacks |
| M5 replay baseline | Unchanged ([`m5/v4/replay`](../../../m5/v4/replay/README.md)) | Unchanged ([`m6/2/1`](../1/README.md)) | Unchanged; `default_event_index()` keeps exact existing defaults unless `extra_adapters` is supplied |

## Verification results

All tests ran offline with **$0 spend** and zero network access:

| Suite | Result |
|---|---|
| `test_planets_moon_adapter` (8 tests) | **8 / 8 passed** |
| `test_event_index` (11 tests) | **11 / 11 passed** |
| `test_event_geometry` (5 tests) | **5 / 5 passed** |
| `test_event_catalogue` (8 tests) | **8 / 8 passed** |
| **Combined total** | **32 / 32 passed** (0.216 s) |

(Existing pre-existing `ResourceWarning` / FastAPI `DeprecationWarning` messages from `m4.sky.retained` / FastAPI on Python 3.14 were observed; neither comes from `planets_moon_adapter.py`.)

## Limitations and evidence boundaries

- **AIRLESS geometric-center convention:** Horizons `AIRLESS` topocentric altitudes exclude weather-dependent atmospheric refraction and solar/lunar semi-diameter; real horizon rise/set times can differ by ~2–4 minutes near `0°` elevation.
- **Moon phase approximation:** Topocentric Sun–Moon angular separation yields illuminated fraction `k = (1 - cos ψ) / 2`, omitting Earth–Moon/Sun distance ratio (~0.2%) and libration. Near exact New/Full Moon or with a single sample / isolated gap, waxing/waning trend is reported as `unknown`.
- **No cloud, light-dome, or DEM horizon data attached:** `dark_moonless` windows reflect Sun/Moon geometry only. Real terrain horizons arrive in M6.3.4 / M6.4.3; weather/cloud overlap stays in Trip / Compare.
- **No calibrated probabilities:** `probability_claim_status` is fixed to `"none"`.
- **Short retained Sun/Moon window:** The retained M4 local cache covers `2026-12-23T00:00Z`–`03:00Z` only and expires `2026-12-29T18:11:12.862712Z`. Multi-day live Horizons acquisition is outside this offline $0 issue.
- **`event_index.intersect_site_horizon` remains gap-unaware directly:** Callers holding `EphemerisSeries` objects with potential time gaps should use `gap_safe_site_visibility()` (or inspect `metadata["site_analysis"][site_id]["gaps"]`).

## Handoff notes for M6.5.3 (`#844`)

- Register `PlanetsMoonAdapter` via `default_event_index(extra_adapters=(adapter,))` or `register_planets_moon_adapter(index)` when assembling the combined M6 planner/UI flow.
- Keep `retained` and `simulation` series in **separate** `PlanetsMoonAdapter` instances (mixed `evidence_kind` inside one adapter raises `EventIndexError("mixed_evidence_kinds")`).
- Surface `metadata["site_analysis"][site_id]["gaps"]`, `suppressed_events`, and `dark_sky_windows[site_id]["unknown_windows"]` explicitly in the UI so users see missing intervals as `unknown` / `unavailable`, never bridged lines.
- Use `gap_safe_site_visibility()` whenever intersecting a potentially gapped `EphemerisSeries` against a real `HorizonProfile`.
- Always pass an explicit `expires_utc` policy (or handle `status: "stale"`) when displaying the retained `#18` Jupiter reference.

## Reproduction commands

Run from `/Users/tusharsariya/Projects/advancedWeather-829-m6` (or the repository root):

```sh
# 1. Run M6.2.2 adapter + M6.2.1 index + M5 geometry/catalogue regression suites
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest poc.map.server.avalon.test_planets_moon_adapter \
  poc.map.server.avalon.test_event_index \
  poc.map.server.avalon.test_event_geometry \
  poc.map.server.avalon.test_event_catalogue -v

# 2. Verify retained #18 Jupiter + local Dec 23 Sun/Moon outputs (read-only, offline)
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python -B -c "
import json
from poc.map.server.avalon.event_index import EventIndex, EventQuery
from poc.map.server.avalon.planets_moon_adapter import build_retained_planets_moon_adapter
adapter, status = build_retained_planets_moon_adapter()
print('LOAD_STATUS:', json.dumps(status, sort_keys=True))
idx = EventIndex(); idx.register_adapter(adapter)
print('JUP:', idx.query(EventQuery(start_utc='2027-01-10T01:30:00Z', end_utc='2027-01-10T02:30:00Z', decision_cutoff_utc='2026-12-23T21:00:00Z', categories=('planets',), evidence_kinds=('retained',)))['status'])
print('DEC23:', idx.query(EventQuery(start_utc='2026-12-23T00:00:00Z', end_utc='2026-12-23T03:00:00Z', decision_cutoff_utc='2026-12-23T01:00:00Z', as_of_utc='2026-12-23T21:00:00Z', categories=('moon_dark_sky',), evidence_kinds=('retained',)))['status'])
"
```
