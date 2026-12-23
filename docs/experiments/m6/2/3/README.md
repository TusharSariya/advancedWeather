# M6.2.3 · Find solar and lunar eclipse contacts by site

December 23, 2026 · [Issue #830](https://github.com/TusharSariya/advancedWeather/issues/830) · [Parent #818](https://github.com/TusharSariya/advancedWeather/issues/818) · [Upstream M6.2.1 (#827)](https://github.com/TusharSariya/advancedWeather/issues/827) · [Downstream M6.5.3 (#844)](https://github.com/TusharSariya/advancedWeather/issues/844) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `40d500f9cca107a4940c872b34c326149e2fa333` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.2.3 implements an `EventAdapter` plugin (`avalon-eclipse-adapter/v1`, `category: "eclipse"`) for [`event_index.py`](../../../../../poc/map/server/avalon/event_index.py) without modifying `event_index.py` (avoiding merge conflicts with `#829` and `#831`–`#833`). It ingests:

- Published per-site solar eclipse local circumstances (`SolarSiteCircumstances`),
- Polynomial Besselian solar eclipse elements (`SolarBesselianElements`) solved per observer site on the WGS84 ellipsoid via `solve_solar_besselian()`,
- Published lunar eclipse contact tables (`LunarEclipseRecord`) paired with site-matched Moon altitude/azimuth tracks (`SkyPoint`) and/or explicit local moonset/moonrise times, and
- Merged M5 [`eclipse_geometry.py`](../../../../../poc/map/server/avalon/eclipse_geometry.py) (`#709`) records via `solar_record_from_eclipse_geometry()` and `lunar_record_from_eclipse_geometry()`.

Every output enforces ADR 0001 (UTC joins, `America/St_Johns` display, explicit release/receipt/valid/expiry timestamps, strict decision-cutoff exclusion) and ADR 0002 (explicit `evidence_kind`, strict site isolation, zero silent fixture fallback, no uncalibrated probability claims).

## Artifacts

- Adapter plugin & Besselian/moonset solvers: [`eclipse_adapter.py`](../../../../../poc/map/server/avalon/eclipse_adapter.py)
- Regression test suite: [`test_eclipse_adapter.py`](../../../../../poc/map/server/avalon/test_eclipse_adapter.py)
- Experiment report: `docs/experiments/m6/2/3/README.md` (this file)
- Core index & M5 geometry kept untouched: [`event_index.py`](../../../../../poc/map/server/avalon/event_index.py), [`eclipse_geometry.py`](../../../../../poc/map/server/avalon/eclipse_geometry.py), [`event_catalogue.py`](../../../../../poc/map/server/avalon/event_catalogue.py)

## Inputs and evidence classification

No live NASA GSFC, USNO, or SVS payloads were fetched during this offline task (see [`source-eclipse/README.md`](../../../source-eclipse/README.md) for the prior source audit and open native-archive metadata checks). All test records below are clearly labeled synthetic/simulation inputs or test-harness mocks and are **never** served as real provider observations.

| Input | Evidence kind | Sites | Purpose |
|---|---|---|---|
| `build_synthetic_eclipse_adapter()` — `synthetic-solar-2026-08-12` | `simulation` | `synthetic-totality-site`, `st-johns`, `whitbourne` | Distant global total solar eclipse where Avalon anchors experience partial-only contacts (`NO C2/C3`, `NO totality`) and mandatory NASA safety notice |
| `build_synthetic_eclipse_adapter()` — `synthetic-lunar-2027-02-20` | `simulation` | `st-johns`, `whitbourne` | Distant total lunar eclipse continuing past local moonset (`11:00:00Z` St. John's, `11:03:45Z` Whitbourne) with `0.01 s` verbatim contact precision |
| Synthetic `SolarBesselianElements` (`_synthetic_besselian`) | `simulation` | `st-johns` (public anchor) | Verifies WGS84 polynomial evaluation across `total` (`l2 < 0`), `partial` (shifted `y0`), `annular` (`l2 > 0`), and `none` cases |
| Replay cutoff `2026-12-23T21:00:00Z` negative checks | `provider` (empty) / `simulation` | `st-johns`, `whitbourne` | Verifies `coverage_missing` with zero silent fallback, site isolation, late-edition exclusion, `stale`, and `expired` responses |
| Merged M5 `SolarTrack` / `LunarPhases` / `MoonTrack` (`#709`) | `simulation` | `st-johns`, `whitbourne` | Verifies direct bridge helpers preserve M5 partial-only and horizon-crossing results |

## Observed outputs (synthetic fixtures — NOT provider measurements)

### 1. Solar eclipse: partial site inherits NO totality + NASA safety notice

- **Event:** `synthetic-solar-2026-08-12` (`global_phase: "total"`, `distant_event: True`, `weather_required: False`, `evidence_kind: "simulation"`, decision cutoff `2026-08-01T00:00:00Z`).

| Site | Phase | `has_totality` | `C1` | `C2` | `MAX` | `C3` | `C4` | Central duration (s) | Naked-eye safe |
|---|---|---|---|---|---|---|---|---|---|
| `synthetic-totality-site` | `total` | `True` | `16:45:12.40Z` | `17:48:03.25Z` | `17:49:10.10Z` | `17:50:16.95Z` | `18:52:41.80Z` | `133.7` | `totality_only_c2_to_c3` |
| `st-johns` | `partial` | `False` | `16:50:05.30Z` | `None` | `17:44:22.15Z` | `None` | `18:36:11.60Z` | `None` | `False` |
| `whitbourne` | `partial` | `False` | `16:49:50.20Z` | `None` | `17:43:58.45Z` | `None` | `18:35:40.90Z` | `None` | `False` |

- Every solar edition and every solar site response attaches a mandatory `safety_notice` (`source: "NASA Solar Eclipse Viewing Safety"`, `iso_filter_standard: "ISO 12312-2"`, `reference_url: "https://science.nasa.gov/eclipses/safety/"`, explicit optical-filter warning, and `"NO totality"` message for partial sites).
- Verbatim trailing fractional digits (`.30Z`, `.60Z`, `.40Z`, `.80Z`, `.10Z`) are preserved alongside `precision_seconds: 0.01` and `America/St_Johns` `local_iso_verbatim`.
- `SolarSiteCircumstances.__post_init__` fails closed (`EventIndexError`) if a `partial` site includes `C2`/`C3` or positive `central_duration_seconds`, or if a `none` site includes any solar contact.

### 2. Synthetic Besselian solver (`solve_solar_besselian`) at `st-johns`

| Case | `phase` | `has_totality` | `has_annularity` | `magnitude` | `obscuration_fraction` | `central_duration_seconds` | Contacts |
|---|---|---|---|---|---|---|---|
| Centerline (`l2 = -0.015`) | `total` | `True` | `False` | `1.036498` | `1.0` | `420.7867` | `C1, C2, MAX, C3, C4` |
| Shifted (`y0 + 0.15`) | `partial` | `False` | `False` | `0.746499` | `0.694845` | `None` | `C1, MAX, C4` |
| Annular (`l2 = +0.020`) | `annular` | `False` | `True` | `0.970807` | `0.886636` | `359.3607` | `C1, C2, MAX, C3, C4` |
| Outside (`y0 + 0.90`) | `none` | `False` | `False` | `0.0` | `0.0` | `None` | none |

Obscuration reuses `eclipse_geometry._obscuration()` directly. Narrow central eclipses shorter than `sample_step_seconds` are caught by the `t_max` bracket fallback.

### 3. Lunar eclipse: local moonset clipping and precision retention

- **Event:** `synthetic-lunar-2027-02-20` (`global_phase: "total"`, `precision_seconds: 0.01`, `evidence_kind: "simulation"`, decision cutoff `2026-12-23T21:00:00Z`).

| Site | Status | Local moonset (UTC) | Clipped visible window (UTC) | Visible dur (s) | Totality visible / total (s) | `U3` (`11:34:54.50Z`) |
|---|---|---|---|---|---|---|
| `st-johns` | `visible_clipped` | `2027-02-20T11:00:00Z` | `08:15:10.4Z` .. `11:00:00Z` | `9889.6` | `2094.5` / `4189.0` | `visible: False` (`after_moonset`) |
| `whitbourne` | `visible_clipped` | `2027-02-20T11:03:45Z` | `08:15:10.4Z` .. `11:03:45Z` | `10114.6` | `2319.5` / `4189.0` | `visible: False` (`after_moonset`) |

- Post-moonset contacts (`U3`: `11:34:54.50Z`, `U4`: `12:41:37.20Z`, `P4`: `13:44:49.60Z`) are retained verbatim with `precision_seconds: 0.01` and marked `visible: False`, `visibility_reason: "after_moonset"`.
- Additional unit tests verify `before_moonrise` clipping with explicit `site_moon_events`, `America/St_Johns` midnight crossing (`2027-02-28T22:45:30.25-03:30` to `2027-03-01T02:00:00-03:30`), terrain `HorizonProfile` obstruction (`terrain_obstructed`), below-horizon `not_visible`, and `below_horizon_uncertainty` when altitude falls inside `±altitude_uncertainty_deg`.

### 4. Negative cases, cutoff enforcement, and site isolation

- Querying `evidence_kinds=("provider",)` at `2026-12-23T21:00:00Z` (or `2026-08-01T00:00:00Z`) with an empty provider adapter alongside the synthetic simulation adapter returns `status: "coverage_missing"`, `events: []`, `silent_fallback_permitted: False`.
- Missing site circumstances (`whitbourne` absent while `st-johns` is `total`) return `status: "unknown"`, `phase: "unknown"`, `has_totality: False`, `contacts: {}`, `missing_reasons: ["missing_site_circumstances"]`, and still include the mandatory NASA `safety_notice`.
- Missing site Moon track / moonset returns `horizon_status: "unknown"`, `visible_intervals: []`, all contacts `visible: None` (`horizon_unknown`).
- Late edition (`r2-late`, received `2026-12-23T21:10:00Z`) is excluded before winner selection at `2026-12-23T21:00:00Z`, leaving `r1` selected and auditing `excluded_editions: [{"revision": "r2-late", "reason": "receipt_after_cutoff"}]`.
- Missing `expires_utc` returns `status: "stale"` (`missing_expires`); past `expires_utc` returns `status: "expired"` (`snapshot_expired`); mismatched observer height returns `status: "unavailable"` (`observer_elevation_or_datum_mismatch`).
- Mixing record `evidence_kind` against adapter `evidence_kind` raises `EventIndexError("evidence_kind_mismatch")`.
- Naive timestamps without UTC offset raise `EventIndexError("missing_or_invalid_offset")`.
- `probability_claim_status` is always `"none"`.

## Comparison vs. pinned M5 eclipse geometry (`#709`) and M6.2.1 (`#827`)

| Aspect | Pinned M5 (`eclipse_geometry.py` / `#709`) | M6.2.3 (`eclipse_adapter.py` / `#830`) |
|---|---|---|
| Event index integration | Standalone `eclipse_sky()` call via `event_catalogue.py` | Conforms to `EventAdapter` protocol in [`event_index.py`](../1/README.md) (`register_eclipse_adapter()`) |
| Solar contact sources | Linear separation track only (`SolarTrack`) | Published per-site circumstances + WGS84 Besselian element solver + M5 `SolarTrack` bridge |
| Solar viewing safety | No structured safety warning in geometry output | Mandatory NASA `ISO 12312-2` `safety_notice` on every solar edition & site (`naked_eye_safe_during_event: False` for partial/annular) |
| Partial-site isolation | Partial-only fixture omits C2/C3 | Enforced both in Besselian solver and via fail-closed invariant in `SolarSiteCircumstances` + missing-site `unknown` isolation |
| Lunar moonset/moonrise clipping | Uncertainty-shrunk `above_horizon_intervals` per phase | Retains all contacts verbatim with `precision_seconds`, marks `after_moonset` / `before_moonrise` / `terrain_obstructed`, and clips `visible_intervals` & `phase_visibility` cleanly at moonset/moonrise |
| Precision retention | `_format_utc()` strips trailing fractional zeros | Preserves verbatim fractional digits (`utc`, `local_iso_verbatim`, `precision_seconds`) |
| Edition lifecycle | Single snapshot `available()` check | Multi-edition ADR 0001 pre-cutoff dedup, audit trail, explicit `stale` / `expired` / `coverage_missing`, strict single-`evidence_kind` enforcement |

Reference docs: [`docs/experiments/avalon/event-geometry/eclipses/README.md`](../../../avalon/event-geometry/eclipses/README.md), [`docs/experiments/m6/2/1/README.md`](../1/README.md).

## Limitations and open gaps

- **No acquired NASA/USNO primary payloads in this offline run:** Real `2026-08-12` or `2027`–`2029` published Besselian element tables / local circumstances require an approved fetch or retained local archive with verified release/receipt/CRS/limb metadata before registering a `"provider"` or `"retained"` adapter instance.
- **Round-disc Besselian approximation:** `solve_solar_besselian()` does not apply lunar limb topography corrections (e.g., SLDEM2015 / Watts charts), so grazing contacts remain flagged for future limb-adjusted models (matching M5 `#709`).
- **Horizon clipping basis:** `visible_intervals` clips at the mathematical 0° horizon (or site `HorizonProfile` minimum altitude when supplied) without shrinking the interval endpoints by `altitude_uncertainty_deg`; individual contacts inside `±altitude_uncertainty_deg` are marked `visible: None` (`below_horizon_uncertainty`). Atmospheric refraction is not modeled.
- **Not wired into `default_event_index()`:** Deliberately left out of `default_event_index()` so `event_index.py` stays conflict-free for sibling M6.2 tasks and synthetic fixtures never appear under default queries.

## Reproduction commands

Run from the repository root using the local Avalon virtualenv (zero network, zero spend):

```sh
PYTHONPATH=poc/map/server:. \
  /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -W ignore::ResourceWarning -m unittest -v \
  poc.map.server.avalon.test_eclipse_adapter \
  poc.map.server.avalon.test_eclipse_geometry \
  poc.map.server.avalon.test_event_index \
  poc.map.server.avalon.test_event_catalogue
```

Result: **33 / 33 passed** (0.100 s).

Whitespace check against base commit:

```sh
git diff --check 40d500f9cca107a4940c872b34c326149e2fa333..HEAD
```

## Handoff notes for M6.5.3 (`#844`)

- Import `EclipseAdapter`, `register_eclipse_adapter`, `build_synthetic_eclipse_adapter`, `solve_solar_besselian`, `solar_safety_notice`, and the M5 bridge helpers from `poc.map.server.avalon.eclipse_adapter`.
- Call `register_eclipse_adapter(index, adapter)` to expose `category="eclipse"` through `EventIndex.query()`, or call `adapter.site_circumstances(event_id, site_id, decision_cutoff_utc=..., as_of_utc=...)` directly for per-site cards.
- Render `safety_notice` prominently on **every** solar eclipse view (especially partial sites, where `naked_eye_safe_during_event` is `False`), and display `clipped_at_moonset` / `clipped_at_moonrise` badges alongside verbatim `utc` / `local.local_iso_verbatim` timestamps for lunar eclipses.
- Keep `evidence_kind` badges visible (`provider`, `retained`, `simulation`, `unknown`) and respect `distant_event: True` / `weather_required: False` so distant eclipses remain plannable without requiring short-range weather snapshots.
