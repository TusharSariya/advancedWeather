# M6.2.4 · Plan meteor showers, deep sky and custom coordinates

December 23, 2026 · [Issue #831](https://github.com/TusharSariya/advancedWeather/issues/831) · [Parent #818](https://github.com/TusharSariya/advancedWeather/issues/818) · [Upstream M6.2.1 (#827)](../1/README.md) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `e8b14309a90c27f83d3b6da8b8039bc2d8784302` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.2.4 adds an `EventAdapter` plugin ([`shower_deepsky_adapter.py`](../../../../../poc/map/server/avalon/shower_deepsky_adapter.py)) for [`event_index.py`](../../../../../poc/map/server/avalon/event_index.py) covering categories `meteor_shower`, `deep_sky`, and `custom` without modifying `event_index.py` (registered via `default_event_index(extra_adapters=...)` or `index.register_adapter(...)`).

It provides:
- **Meteor showers (`MeteorShowerRecord`, `parse_imo_shower_record`):** dated activity intervals, peak UTC intervals, solar longitude, linearly drifting radiants (with RA `0°/360°` wraparound and declination-bounds checking), and IMO-schema local extract parsing.
- **Stable midnight-crossing ID:** canonical `event_id` is anchored to `{provider_id}:meteor_shower:{shower_id}:{activity_start_utc[:10]}` so a shower crossing `00:00` in `America/St_Johns` (or `00:00 UTC`) keeps **one** stable `event_id`, never split into two events.
- **ZHR honesty (ADR 0002):** `nominal_zhr` is labeled `zhr_is_guaranteed_rate: false` and `observed_rate_status: "uncalibrated_reference_only"`, listing attenuation factors (`radiant_altitude`, `limiting_magnitude`, `moonlight`, `cloud_and_sky_blockage`, `observer_field_of_view`). `probability_claim_status` is fixed to `"none"`.
- **Named deep-sky fields (`DeepSkyFieldRecord`, `parse_simbad_field_record`, `build_reference_deep_sky_fields`):** built-in literature J2000 entries for `M31`, `M42`, `M45`, and `NGC 7000` with angular field extent (`field_extent_arcmin`, `major_arcmin`, `minor_arcmin`), position angle, integrated magnitude, surface brightness, and explicit provenance; plus a SIMBAD-shaped parser accepting `ra_deg` or `ra_hours` (`× 15`).
- **Validated custom coordinates (`CustomCoordinateTarget`, `validate_custom_target`):** strict validation of `ra_deg` in `[0.0, 360.0)`, `dec_deg` in `[-90.0, +90.0]`, explicit `epoch` (`J2000`, `J2000.0`, `ICRS`, or `JYYYY(.fff)`), positive finite `field_extent_arcmin`, `position_angle_deg` in `[0.0, 180.0)`, and recursive rejection of private observer coordinate keys (`lat`, `lon`, `lng`, `latitude`, `longitude`, `coordinates`, `coords`, `gps`).
- **Honest Moon angular separation (`MoonEphemerisTrack`, `moon_track_from_ephemeris_series`, `compute_moon_separation_for_track`):** exact spherical angular separation from eligible, contemporaneous, same-site topocentric Moon samples; marked `moon_separation_status: "unknown"` when Moon data is missing, stale, expired, mismatched site, or post-cutoff.
- **M5 compatibility bridges:** reuses `object_geometry._vector` and `object_geometry._horizontal` and provides `to_object_geometry_radiant()` / `to_object_geometry_field()`.

## Artifacts

- Plugin module: [`poc/map/server/avalon/shower_deepsky_adapter.py`](../../../../../poc/map/server/avalon/shower_deepsky_adapter.py)
- Regression suite: [`poc/map/server/avalon/test_shower_deepsky_adapter.py`](../../../../../poc/map/server/avalon/test_shower_deepsky_adapter.py)
- No edits to `event_index.py`, keeping this PR conflict-free with M6.2.3/M6.2.5/M6.2.6.

## Inputs and dated provenance

| Dataset | `evidence_kind` | Source / Edition | Window (UTC) | Provenance notes |
|---|---|---|---|---|
| Real Moon cache at `st-johns` & `whitbourne` | `retained` | Read-only local M4 cache via `m4.sky.sample` (`planets_moon_adapter.load_retained_sun_moon_series`) · NASA/JPL Horizons DE441 | `2026-12-23T00:00:00Z`–`03:00:00Z` (hourly, 4 samples/site) | `received_utc`: `2026-12-22T18:11:14.415754Z` / `14.868554Z`, `expires_utc`: `2026-12-29T18:11:12.862712Z` |
| Deep-sky reference fields (`M31`, `M42`, `M45`, `NGC 7000`) | `retained` (explicitly attributed literature ref) | `REFERENCE_DEEP_SKY_FIELDS` (`messier-ngc-j2000-ref/v1`) | Caller-supplied (`2026-12-23T00:00:00Z`–`03:00:00Z` in verification) | Static published J2000 coordinates, **not** a live SIMBAD TAP query; callers must supply explicit `received_utc` and `expires_utc` |
| Synthetic Ursids midnight-crossing shower | `simulation` | Unit test fixture in `test_shower_deepsky_adapter.py` | `2026-12-24T03:00:00Z`–`06:00:00Z` (`2026-12-23 23:30 NST` → `2026-12-24 02:30 NST`) | `received_utc`: `2026-12-23T20:00:00Z`, `expires_utc`: `2026-12-30T00:00:00Z` |
| Synthetic IMO calendar fixture | `simulation` | [`docs/experiments/source-imo/fixture.json`](../../../source-imo/fixture.json) | `2027-01-09T23:30:00Z`–`2027-01-10T00:30:00Z` | Tested both verbatim (`radiant_epoch: null` → rejected with `missing_epoch`) and with explicit `J2000` |
| Synthetic SIMBAD fixture | `simulation` | [`docs/experiments/source-simbad/fixture.json`](../../../source-simbad/fixture.json) | Static `J2000.0` (`ra_hours: 2` → `30.0°`) | `pmra`/`pmdec` `null` preserved as `proper_motion_status: "unknown"` |
| Replay cutoff for negative cases | n/a | Issue #831 / ADR 0001 | `decision_cutoff_utc = 2026-12-23T21:00:00Z` | Late receipt `2026-12-23T21:30:00Z` excluded; stale/expired surfaced honestly |

No raw provider payloads, API keys, private coordinates, or personal routes were committed.

## Results

### 1. Meteor shower crossing local midnight (`America/St_Johns`)

Synthetic Ursids shower (`2026-12-23 23:30:00-03:30` → `2026-12-24 02:30:00-03:30`, i.e. `2026-12-24T03:00:00Z` → `06:00:00Z`):
- Querying the full interval, pre-midnight slice (`03:00Z`–`03:29Z`), and post-midnight slice (`03:30Z`–`06:00Z`) all return **one identical `event_id`**: `test-shower-sim:meteor_shower:ursids:2026-12-24`.
- `crosses_local_midnight: true` on both the event and site visibility intervals.
- Moving radiant drifts linearly from `(217.0°, 76.0°)` at `03:00Z` to `(217.15°, 75.975°)` at `06:00Z` (`+1.2°/day` RA, `-0.2°/day` Dec). RA wraparound across `360° → 0°` is verified (`359.5° + 1.0° → 0.5°`); drifting past `+90°` Dec raises `EventIndexError("invalid_declination")`.
- `metadata.zhr`: `nominal_zhr: 10.0`, `zhr_is_guaranteed_rate: false`, `observed_rate_status: "uncalibrated_reference_only"`, `probability_claim_status: "none"`.

### 2. Named deep-sky fields with real Dec 23 Moon separation (`retained` M4 cache)

Evaluated on `2026-12-23T00:00:00Z`–`03:00:00Z` (`decision_cutoff_utc = 2026-12-23T01:00:00Z`, `as_of_utc = 2026-12-23T21:00:00Z`) using real retained DE441 Moon positions (read-only local M4 cache; unit tests mirror those numbers deterministically offline so CI has no cache dependency):

| Target | Extent (arcmin) | Site | Alt `00Z` (°) | Az `00Z` (°) | Alt `03Z` (°) | Az `03Z` (°) | Moon sep min–max (°) | `moon_separation.status` |
|---|---:|---|---:|---:|---:|---:|---:|---|
| M31 | 178.0 | `st-johns` | 69.060 | 262.937 | 39.249 | 291.635 | 53.698–54.776 | `available` |
| M31 | 178.0 | `whitbourne` | 69.641 | 262.496 | 39.726 | 291.295 | 53.707–54.783 | `available` |
| M42 | 85.0 | `st-johns` | 23.946 | 129.644 | 37.049 | 180.178 | 33.301–33.495 | `available` |
| M42 | 85.0 | `whitbourne` | 23.595 | 128.819 | 37.185 | 179.128 | 33.301–33.492 | `available` |
| M45 | 110.0 | `st-johns` | 62.575 | 142.458 | 58.133 | 232.242 | 16.448–17.860 | `available` |
| M45 | 110.0 | `whitbourne` | 62.332 | 140.819 | 58.665 | 231.231 | 16.457–17.871 | `available` |
| NGC 7000 | 120.0 | `st-johns` | 34.389 | 300.421 | 12.126 | 325.507 | 90.165–90.885 | `available` |
| NGC 7000 | 120.0 | `whitbourne` | 34.808 | 300.082 | 12.334 | 325.006 | 90.171–90.889 | `available` |

### 3. Validation & negative-case verification

| Scenario | Verified outcome |
|---|---|
| Invalid `dec_deg` (`91.0`, `95.0`, `90.001`, `-90.1`, `-90.5`, `NaN`, `Inf`, `-Inf`, `"45.0"`, `True`, `False`, `None`) | Rejected with `EventIndexError("invalid_declination")` (or `missing_field` for `None` in JSON payload) |
| Invalid `ra_deg` (`-0.01`, `360.0`, `400.0`, `NaN`, `Inf`, `"120"`, `True`, `None`) | Rejected with `EventIndexError("invalid_ra")` |
| Invalid/unsupported `epoch` (`""`, `"unknown"`, `"B1950"`, `"J9999"`, `"J1700"`, `None`, `2000`) | Rejected with `EventIndexError("invalid_epoch")` |
| Invalid `field_extent_arcmin` / `minor_arcmin` (`0`, negative, `NaN`, `Inf`, bool, str, `> 10800`, `minor > major`) | Rejected with `EventIndexError("invalid_field_extent")` |
| Private coordinate keys (`lat`, `lon`, `lng`, `latitude`, `longitude`, `coordinates`, `coords`, `gps`) nested in metadata | Rejected recursively with `EventIndexError("private_coordinates_forbidden")` |
| Moon missing / stale (`expires_utc=None`) / expired / received after cutoff / mismatched site | `moon_separation.status == "unknown"`, `min_separation_deg: null`, `matched_sample_count: 0`, explicit reason recorded |
| Event late receipt (`2026-12-23T21:30:00Z > 21:00:00Z`) | `status: "coverage_missing"`, `events: []`, `late_excluded_count: 1` |
| Event stale (`expires_utc=None`) / expired (`expires_utc < as_of_utc`) | `status: "stale"` / `"expired"`, `events: []` |
| Query `evidence_kinds=("provider",)` against simulation-only adapter | `status: "coverage_missing"`, `silent_fallback_permitted: false` (no silent fallback) |
| Mixing `simulation` and `retained` in one adapter instance | Rejected with `EventIndexError("mixed_evidence_kinds")` |
| IMO fixture with `radiant_epoch: null` / `time_scale: "UT1"` | Rejected with `missing_epoch` / `unsupported_time_scale` |

## Comparison vs. pinned M5 replay (`#739`) and M6.2.1 (`#827`)

| Aspect | Pinned M5 (`object_geometry.py` / `#739`) | M6.2.1 (`event_index.py` / `#827`) | M6.2.4 (`shower_deepsky_adapter.py` / `#831`) |
|---|---|---|---|
| Meteor showers | Single-instant `Radiant` pointing; no `event_id` grouping across midnight | Bundled simulation stub only | Full activity-interval `EventAdapter` with moving radiant track, one stable midnight-crossing `event_id`, explicit `zhr_is_guaranteed_rate: false`, IMO extract parser |
| Deep-sky & custom coords | Single-instant `Field` pointing; `ra_deg` unbounded mod 360; no Moon separation | No built-in deep-sky/custom adapter | Named `M31`/`M42`/`M45`/`NGC 7000` ref fields, SIMBAD parser, strict RA/Dec/epoch/extent/privacy validators, per-site tracks & contemporaneous Moon separation |
| Evidence & cutoff handling | Per-call `available()` check | Index-level ADR 0001/0002 dedup & coverage | Same ADR 0001/0002 rules enforced on Moon ephemeris tracks too; single `evidence_kind` per adapter instance |
| Baseline stability | Unchanged | Unchanged (`event_index.py` untouched) | Plugs in cleanly via `default_event_index(extra_adapters=...)` |

## Verification results

All tests ran offline with **$0 spend** and zero network requests:

| Suite | Result |
|---|---|
| `test_shower_deepsky_adapter` (7 tests) | **7 / 7 passed** |
| `test_object_geometry` (7 tests) | **7 / 7 passed** |
| `test_event_index` (11 tests) | **11 / 11 passed** |
| `test_event_geometry` (5 tests) | **5 / 5 passed** |
| `test_event_catalogue` (8 tests) | **8 / 8 passed** |
| **Combined total** | **38 / 38 passed** (0.150 s) |

(Pre-existing `ResourceWarning` / FastAPI `DeprecationWarning` messages on Python 3.14 originate from `m4.sky.retained` / FastAPI, not `shower_deepsky_adapter.py`.)

## Limitations and evidence boundaries

- **Static J2000 propagation convention:** Reuses `object_geometry._horizontal` (UTC≈UT1 mean sidereal angle, J2000 axes as mean of date, geometric airless topocentric alt/az). Precession, nutation, aberration, and atmospheric refraction are omitted (~0.3° over 26 years for J2000→2026).
- **Linear radiant drift:** Valid near shower maximum; multi-week nonlinear shower arcs require tabulated daily IMO radiants.
- **No live IMO PDF or SIMBAD TAP fetch:** Both parsers operate strictly on local validated records ($0 offline scope). `REFERENCE_DEEP_SKY_FIELDS` holds published Messier/NGC J2000 coordinates, not live SIMBAD TAP payloads.
- **No terrain horizon or cloud overlay attached:** Visibility uses caller-registered `HorizonProfile`s in `EventIndex`; weather/cloud overlap remains in Trip / Compare.
- **No calibrated probabilities:** `probability_claim_status` is always `"none"`, and ZHR is never treated as a guaranteed rate.

## Handoff notes for M6.5.3 (`#844`)

- Register `ShowerDeepSkyAdapter` via `default_event_index(extra_adapters=(adapter,))` or `register_shower_deepsky_adapter(index, adapter)`.
- Keep `retained` and `simulation` records in **separate** adapter instances (`mixed_evidence_kinds` is raised otherwise).
- Convert `planets_moon_adapter.EphemerisSeries` (`target_id="moon"`) with `moon_track_from_ephemeris_series()` to supply contemporaneous Moon separation.
- In the UI, surface `metadata["zhr"]["zhr_is_guaranteed_rate"]` / `note` verbatim so users never read ZHR as a guaranteed count, and render `moon_separation[site_id]["status"] == "unknown"` explicitly instead of defaulting to `0°` or hiding the field.
- Note that `validate_custom_target()` returns structured `EventIndexError(code, message)` suitable for direct form-validation error mapping.

## Reproduction commands

Run from `/Users/tusharsariya/Projects/advancedWeather-831-m6` (or the repository root):

```sh
# 1. Run M6.2.4 adapter + object geometry + event index + M5 geometry/catalogue tests
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest poc.map.server.avalon.test_shower_deepsky_adapter \
  poc.map.server.avalon.test_object_geometry \
  poc.map.server.avalon.test_event_index \
  poc.map.server.avalon.test_event_geometry \
  poc.map.server.avalon.test_event_catalogue -v

# 2. Compute Dec 23 deep-sky Moon separations against the read-only local M4 Moon cache
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python -B -c "
import json
from poc.map.server.avalon.event_index import EventIndex, EventQuery
from poc.map.server.avalon.planets_moon_adapter import load_retained_sun_moon_series
from poc.map.server.avalon.shower_deepsky_adapter import (
    ShowerDeepSkyAdapter, build_reference_deep_sky_fields, moon_track_from_ephemeris_series,
)
series_list, _ = load_retained_sun_moon_series()
moon_tracks = [moon_track_from_ephemeris_series(s) for s in series_list if s.target_id == 'moon']
fields = build_reference_deep_sky_fields(
    evidence_kind='retained', provider_id='avalon-dso-ref',
    received_utc='2026-12-22T19:00:00Z', expires_utc='2026-12-29T18:11:12Z',
    valid_start_utc='2026-12-23T00:00:00Z', valid_end_utc='2026-12-23T03:00:00Z',
    cadence_seconds=3600,
)
idx = EventIndex()
idx.register_adapter(ShowerDeepSkyAdapter(deep_sky_fields=fields, moon_tracks=moon_tracks, provider_id='avalon-dso-ref', evidence_kind='retained'))
res = idx.query(EventQuery(start_utc='2026-12-23T00:00:00Z', end_utc='2026-12-23T03:00:00Z', decision_cutoff_utc='2026-12-23T01:00:00Z', as_of_utc='2026-12-23T21:00:00Z', categories=('deep_sky',), evidence_kinds=('retained',)))
print(res['status'], len(res['events']), {e['target_id']: e['metadata']['moon_separation']['st-johns']['min_separation_deg'] for e in res['events']})
"
```
