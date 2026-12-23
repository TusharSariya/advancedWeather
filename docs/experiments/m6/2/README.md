# M6.2 · Combined integration verification (Epic #818)

December 23, 2026 · [Epic #818](https://github.com/TusharSariya/advancedWeather/issues/818) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `8754021e4bfd44d249198d177794303ae88a2b62` (`origin/master`).
Cost: **$0 spend**, offline/local execution only, **0 provider requests**, **0 provider bytes**.

## Summary

All six M6.2 modules (`event_index.py` and five event-class `EventAdapter` plugins) register cleanly together on a single Avalon `EventIndex` (`avalon-event-index/v1`), cover all ten index categories (`planets`, `moon_dark_sky`, `eclipse`, `meteor_shower`, `deep_sky`, `custom`, `comet`, `occultation`, `satellite_pass`, `aurora`), and serve verified HTTP queries over `GET`/`POST /avalon/events/query` while keeping `provider`, `retained`, and `simulation` evidence strictly separated per [ADR 0001](../../../decisions/0001-forecast-availability.md) and [ADR 0002](../../../decisions/0002-provider-fidelity.md).

No stale, expired, late, or unverified recommendation survives into `events[]`. Missing site geometry, missing tracks, missing Moon ephemeris, and missing horizons remain explicitly `unknown` and are never borrowed across sites or filled from fixtures.

## Integrated modules (all merged on `origin/master`)

| Child | Issue | Module | Categories | Report |
|---|---|---|---|---|
| M6.2.1 | [#827](https://github.com/TusharSariya/advancedWeather/issues/827) | [`event_index.py`](../../../../poc/map/server/avalon/event_index.py) | Registry, dedup, horizon intersection, HTTP routes | [`m6/2/1/README.md`](1/README.md) |
| M6.2.2 | [#829](https://github.com/TusharSariya/advancedWeather/issues/829) | [`planets_moon_adapter.py`](../../../../poc/map/server/avalon/planets_moon_adapter.py) | `planets`, `moon_dark_sky` | [`m6/2/2/README.md`](2/README.md) |
| M6.2.3 | [#830](https://github.com/TusharSariya/advancedWeather/issues/830) | [`eclipse_adapter.py`](../../../../poc/map/server/avalon/eclipse_adapter.py) | `eclipse` | [`m6/2/3/README.md`](3/README.md) |
| M6.2.4 | [#831](https://github.com/TusharSariya/advancedWeather/issues/831) | [`shower_deepsky_adapter.py`](../../../../poc/map/server/avalon/shower_deepsky_adapter.py) | `meteor_shower`, `deep_sky`, `custom` | [`m6/2/4/README.md`](4/README.md) |
| M6.2.5 | [#832](https://github.com/TusharSariya/advancedWeather/issues/832) | [`transient_events_adapter.py`](../../../../poc/map/server/avalon/transient_events_adapter.py) | `comet`, `occultation`, `satellite_pass` | [`m6/2/5/README.md`](5/README.md) |
| M6.2.6 | [#833](https://github.com/TusharSariya/advancedWeather/issues/833) | [`aurora_adapter.py`](../../../../poc/map/server/avalon/aurora_adapter.py) | `aurora` | [`m6/2/6/README.md`](6/README.md) |

Combined integration test suite: [`poc/map/server/avalon/test_m6_epic2_integration.py`](../../../../poc/map/server/avalon/test_m6_epic2_integration.py).

## Inputs and evidence separation

| Input | `evidence_kind` | Source / Provenance | Dates (UTC) |
|---|---|---|---|
| Jupiter track (`st-johns`, `whitbourne`) | `retained` | Committed [`docs/experiments/18-jupiter-track/`](../../18-jupiter-track/README.md) (`jup365_merged`, NASA/JPL Horizons v1.2, `source_date: 2026-12-21`, `received_utc: 2026-12-21T18:19:35.10843Z`; caller policy expiry `2027-01-11T00:00:00Z` tested alongside `expires_utc: None`) | `2027-01-10T00:00Z`–`05:00Z` |
| Sun & Moon (`st-johns`, `whitbourne`) | `retained` | Deterministic offline DE441 envelopes matching verified 2026-12-23 Horizons values (`source_date: 2026-12-22`, `expires_utc: 2026-12-29T18:11:12.862712Z`); zero dependency on `~/.local/state/` | `2026-12-23T00:00Z`–`03:00Z` |
| Deep-sky fields (`M31`, `M42`, `M45`, `NGC 7000`) | `retained` | `build_reference_deep_sky_fields()` static J2000 literature coordinates paired with retained Dec 23 Moon tracks (`source_date: 2026-12-22`, `expires_utc: 2026-12-29T18:11:12Z`) | `2026-12-23T00:00Z`–`03:00Z` |
| Solar & lunar eclipses | `simulation` | `build_synthetic_eclipse_adapter()` (`synthetic-solar-2026-08-12`, `synthetic-lunar-2027-02-20`, `source_date: 2026-07-01`) | `2026-08-12`, `2027-02-20` |
| Ursids shower & custom NGC 1499 target | `simulation` | Synthetic fixtures in `test_m6_epic2_integration.py` (`source_date: 2026-12-23`, `expires_utc: 2026-12-30T00:00:00Z`) | `2026-12-24T00:00Z`–`06:00Z` |
| Comet, occultation & illuminated satellite pass | `simulation` | `build_synthetic_transient_adapter()` (`source_date: 2026-12-23`; occultation and pass cover `st-johns` only) | `2026-12-24T00:00Z`–`03:31Z` |
| OVATION aurora replay | `simulation` | `build_replay_aurora_fixture()` (`22:00Z` edition received `20:58Z`, `23:15Z` edition received `21:05Z`, `arrival_plus_setup_utc: 23:10Z`) | `2026-12-23T22:00Z`–`23:15Z` |
| Live provider query | `provider` | None registered in this offline run | Returns `coverage_missing`, `events: []`, `silent_fallback_permitted: False` |

No raw provider payloads, API keys, private coordinates, or personal routes are included. Only public anchor IDs `st-johns` and `whitbourne` are used.

## Two-site integrated query trace (UTC + `America/St_Johns`, bearings, source dates)

All rows below come directly from querying the integrated `EventIndex` with all five adapters registered simultaneously (`decision_cutoff_utc = 2026-12-23T21:00:00Z` unless noted; `2026-12-23T01:00:00Z` for Dec 23 00–03Z; `2026-08-01T00:00:00Z` for Aug 12 solar eclipse). Note that `default_event_index()` also keeps bundled M5 `horizons-sun-2026-12-23` / `horizons-moon-2026-12-23` records alongside the M6.2.2 adapter output.

| Event ID | Category | Kind | `source_date` | `st-johns` sample bearing (UTC / local / az / compass / alt) | `whitbourne` sample bearing (UTC / local / az / compass / alt) | Horizon / vis |
|---|---|---|---|---|---|---|
| `m6-epic2-planets-moon-retained:jupiter:2027-01-10` | `planets` | `retained` | `2026-12-21` | `2027-01-10T00:00:00Z` / `2027-01-09T20:30:00-03:30` (`NST`) / `79.28° E` / `8.98°` | `2027-01-10T00:00:00Z` / `2027-01-09T20:30:00-03:30` (`NST`) / `78.66° E` / `8.39°` | `unknown` / `unknown` |
| `m6-epic2-planets-moon-retained:moon:2026-12-23` | `moon_dark_sky` | `retained` | `2026-12-22` | `2026-12-23T00:00:00Z` / `2026-12-22T20:30:00-03:30` (`NST`) / `113.53° SE` / `55.25°` | `2026-12-23T00:00:00Z` / `2026-12-22T20:30:00-03:30` (`NST`) / `112.39° E` / `54.78°` | `unknown` / `unknown` |
| `m6-epic2-dso-retained:deep_sky:m31:2026-12-23` | `deep_sky` | `retained` | `2026-12-22` | `2026-12-23T00:00:00Z` / `2026-12-22T20:30:00-03:30` (`NST`) / `262.94° W` / `69.06°` (Moon sep `53.7°`) | `2026-12-23T00:00:00Z` / `2026-12-22T20:30:00-03:30` (`NST`) / `262.50° W` / `69.64°` (Moon sep `53.7°`) | `unknown` / `unknown` |
| `synthetic-solar-2026-08-12` | `eclipse` | `simulation` | `2026-07-01` | `2026-08-12T16:50:05.3Z` / `2026-08-12T14:20:05.3-02:30` (`NDT`) / `248.0° W` / `41.5°` | `2026-08-12T16:49:50.2Z` / `2026-08-12T14:19:50.2-02:30` (`NDT`) / `247.3° SW` / `42.0°` | `unknown` / `unknown` |
| `synthetic-lunar-2027-02-20` | `eclipse` | `simulation` | `2026-07-01` | `2027-02-20T08:00:00Z` / `2027-02-20T04:30:00-03:30` (`NST`) / `265.0° W` / `24.0°` (clipped `11:00:00Z`) | `2027-02-20T08:00:00Z` / `2027-02-20T04:30:00-03:30` (`NST`) / `264.0° W` / `24.5°` (clipped `11:03:45Z`) | `unknown` / `unknown` |
| `m6-epic2-shower-sim:meteor_shower:ursids:2026-12-24` | `meteor_shower` | `simulation` | `2026-12-23` | `2026-12-24T03:00:00Z` / `2026-12-23T23:30:00-03:30` (`NST`) / `13.06° N` / `37.35°` | `2026-12-24T03:00:00Z` / `2026-12-23T23:30:00-03:30` (`NST`) / `12.84° N` / `37.09°` | `unknown` / `unknown` |
| `m6-epic2-shower-sim:custom:custom-ngc1499-sim:2026-12-24` | `custom` | `simulation` | `2026-12-23` | `2026-12-24T00:00:00Z` / `2026-12-23T20:30:00-03:30` (`NST`) / `118.16° SE` / `70.93°` | `2026-12-24T00:00:00Z` / `2026-12-23T20:30:00-03:30` (`NST`) / `116.44° SE` / `70.49°` | `unknown` / `unknown` |
| `synthetic-comet-c2026-a1` | `comet` | `simulation` | `2026-12-23` | `2026-12-24T00:00:00Z` / `2026-12-23T20:30:00-03:30` (`NST`) / `252.0° W` / `21.5°` | `2026-12-24T00:00:00Z` / `2026-12-23T20:30:00-03:30` (`NST`) / `251.2° W` / `22.1°` | `unknown` / `unknown` |
| `synthetic-occult-star-2026-12-24` | `occultation` | `simulation` | `2026-12-23` | `2026-12-24T01:14:00Z` / `2026-12-23T21:44:00-03:30` (`NST`) / `214.5° SW` / `38.5°` (`D`/`R` resolved) | no track (`missing_site_track`, zero contacts) | `unknown` / `unknown` |
| `synthetic-pass-100123-2026-12-24` | `satellite_pass` | `simulation` | `2026-12-23` | `2026-12-24T03:28:00Z` / `2026-12-23T23:58:00-03:30` (`NST`) / `240.0° SW` / `-4.0°` (shadow entry clipped) | no track (`missing_site_track`, zero intervals) | `unknown` / `unknown` |
| `noaa-swpc-ovation-aurora` | `aurora` | `simulation` | `2026-12-23` | `2026-12-23T22:00:00Z` / `2026-12-23T18:30:00-03:30` (`NST`) / `358.16° N` / `7.49°` (`0` / `native_zero`) | no reading (`missing`, `available: False`) | `unknown` / `unknown` |

When a `HorizonProfile` (`synthetic-dem`, `10.0°` uniform) is registered for `st-johns` **only**, Jupiter resolves to:

- `st-johns`: `horizon_status: "available"`, `visibility_status: "visible"`, interval `2027-01-10T00:06:05.886078Z` → `2027-01-10T05:00:00Z` (`2027-01-09T20:36:05.886078-03:30` → `2027-01-10T01:30:00-03:30` NST, `crosses_local_midnight: true`, `80.384° E` → `152.222° SE`, `17634.114 s`, max alt `53.571°`).
- `whitbourne`: `horizon_status: "unknown"`, `visibility_status: "unknown"`, `visibility_intervals: []`, `horizon_source: None` — never borrowed from `st-johns`.

## Integration checks verified

| Epic / ADR check | Result |
|---|---|
| All 5 adapters register on one `EventIndex`, cover all 10 `CATEGORIES`, and expose `GET`/`POST /avalon/events/query` | PASS (`test_all_five_adapters_register_and_cover_all_categories_two_sites`, `test_faulty_adapter_isolation_m5_comparison_and_http_routes`) |
| Missing geometry / horizon stays `unknown` and is never borrowed across sites | PASS (`test_single_site_horizon_never_borrowed_by_other_site`) |
| Partial solar eclipse site inherits NO totality (`C2`/`C3` `None`, `ISO 12312-2` safety notice); lunar eclipse clips at site-specific moonset while keeping post-moonset contacts verbatim (`0.01 s`) | PASS (`test_eclipse_partial_site_no_totality_and_lunar_moonset_clipping`) |
| Midnight-crossing meteor shower keeps one stable `event_id` across full, pre-midnight, and post-midnight slices; ZHR marked `uncalibrated_reference_only`; expired Moon track yields `moon_separation.status == "unknown"` | PASS (`test_shower_crossing_midnight_keeps_one_event_id_and_zhr_honesty`) |
| Occultation & illuminated pass missing `whitbourne` keep `st-johns` resolved, mark `whitbourne` `unknown` with zero inherited contacts, and return `empty_search` for `whitbourne`-only queries | PASS (`test_occultation_and_pass_missing_whitbourne_inherit_no_contacts`) |
| `22:00 UTC` OVATION aurora target cannot support `23:10 UTC` setup at `21:00 UTC` cutoff (`receipt_after_cutoff` excludes `23:15 UTC` edition); `native_zero` (`0`) stays distinct from `missing` (`None`); flips to supported at `21:10 UTC` reassessment | PASS (`test_aurora_2200_target_cannot_support_2310_setup_and_zero_vs_missing`) |
| Expired sources suppress predictions across all 5 adapters (Jupiter missing policy expiry → `stale`; Dec 23 Sun/Moon/DSO → `expired`; newer expired eclipse/aurora revisions do NOT fall back to older valid revisions; expired OMM/occultation epochs suppress predictions even with future snapshot expiry; `provider`-only query → `coverage_missing`) | PASS (`test_expired_sources_suppress_predictions_across_all_five_adapters`) |
| Faulty sibling adapter isolated in `coverage.adapter_errors` without breaking healthy adapters; HTTP POST rejects private coordinate keys without echoing values and rejects naive timestamps | PASS (`test_faulty_adapter_isolation_m5_comparison_and_http_routes`) |
| Extending query past covered window (`2026-12-24T06:00Z`–`07:00Z`) reports `coverage_partial` with exact `uncovered_gaps` | PASS (`test_all_five_adapters_register_and_cover_all_categories_two_sites`) |
| `probability_claim_status` is `"none"` on index/eclipse/shower/transient responses and `"uncalibrated-withheld"` on aurora; `silent_fallback_permitted` is always `False` | PASS |

## Comparison vs. pinned M5 replay (`event_catalogue.py` / `#739`)

| Case | Pinned M5 (`event_catalogue.event_record` / [`m5/v4/replay`](../../m5/v4/replay/README.md)) | M6.2 integrated (`EventIndex` + 5 adapters) | Effect |
|---|---|---|---|
| Retained Jupiter (`st-johns` & `whitbourne`, `2027-01-10T01:30Z`, no caller policy expiry) | `status: "ready"` (`reason: None`) | `status: "stale"`, `events: []`, `missing_expires` | Refuses to serve unexpirable snapshot as active until explicit policy expiry is asserted |
| Aurora (`22:00Z` target vs `23:10Z` setup at `21:00Z` cutoff) | `status: "expired-before-setup"` | `supports_setup: False`, `forecast_support_status: "unsupported_beyond_forecast_target"`, exposes `next_update_utc` (`21:05Z`) / `local` (`17:35 NST`), separates `native_zero` vs `missing` | Preserves block while adding cadence estimate, zero-vs-missing distinction, and ADR 0001 multi-edition cutoff audit |
| Occultation (`st-johns`, `simulation`, `2027-01-10T01:00Z`) | `status: "unresolved"` (`Complete receipt by the cutoff is unverified.`) | Resolved per site when track + receipt + orbital epoch valid; `unknown` (`missing_site_track`) for absent `whitbourne`; `expired` (`predictions_suppressed: True`) when orbital epoch > 14 d | Isolates site tracks and suppresses stale orbital predictions |
| Multi-class discovery & HTTP | Single `(site, event, evidence)` call | Unified range/category/site query across all 10 categories with `empty_search` vs `coverage_missing` vs `coverage_partial` vs `stale` vs `expired` | Eliminates silent fallback and per-class glue |

## Test verification

All 7 suites ran offline in a single command with **$0 spend**:

```sh
PYTHONPATH=poc/map/server python3 -B -W ignore::ResourceWarning -m unittest -v \
  poc.map.server.avalon.test_event_index \
  poc.map.server.avalon.test_planets_moon_adapter \
  poc.map.server.avalon.test_eclipse_adapter \
  poc.map.server.avalon.test_shower_deepsky_adapter \
  poc.map.server.avalon.test_transient_events_adapter \
  poc.map.server.avalon.test_aurora_adapter \
  poc.map.server.avalon.test_m6_epic2_integration
```

Result: **`Ran 78 tests in 0.400s` — `OK`** (0 failures, 0 errors).

Test breakdown: `test_event_index` (11), `test_planets_moon_adapter` (8), `test_eclipse_adapter` (8), `test_shower_deepsky_adapter` (7), `test_transient_events_adapter` (17), `test_aurora_adapter` (19), `test_m6_epic2_integration` (8).

*(Note: pre-existing `StarletteDeprecationWarning` from `fastapi.testclient` and SQLite `ResourceWarning` from `m4.sky`/`observing_plan` were observed; none originate in `test_m6_epic2_integration.py`.)*

## Unresolved risks, limitations, and decisions

1. **No live provider feeds registered by default:** `default_event_index()` only bundles local retained `m4.sky` references and legacy M5 simulation stubs. Live retrieval/caching of NASA/GSFC eclipses, IMO showers, SIMBAD fields, MPC/Horizons comets, OccultWatcher/IOTA occultations, CelesTrak OMMs, and NOAA SWPC OVATION remains separate approved work with explicit terms/privacy/cost reviews.
2. **Real terrain horizon profiles pending:** Integrated verification uses a synthetic `10°` uniform `HorizonProfile` on `st-johns` only; real DEM/terrain horizons and viewing-direction masks connect in M6.4.3 / M6.5.
3. **SWPC OVATION metadata gaps:** Native OVATION JSON omits `release_utc`, `driver_mode` (`solar_wind` vs `kp_fallback`), and quality flags, so retained snapshots remain `unverified_forecast_mode` (`supports_setup: False`).
4. **No orbital propagation or limb topography:** Transient/eclipse adapters normalize pre-propagated tracks/contacts and apply a round-disc Besselian solver; SGP4/Skyfield OMM propagation and lunar limb topography (SLDEM2015/Watts) are out of scope.
5. **No weather coupling or trip-success probability:** Sky windows reflect astronomical geometry only. Cloud/fog/seeing/travel feasibility stays in M6.3–M6.5 (`probability_claim_status` remains `"none"` or `"uncalibrated-withheld"`). Field calibration is optional and unperformed.
6. **In-memory index registry & duplicate Dec 23 Sun/Moon IDs:** `EventIndex` is stateless across restarts. When `PlanetsMoonAdapter` is registered alongside `default_event_index()`'s bundled `BundledHorizonsAdapter`, both emit distinct `event_id`s for Dec 23 Sun/Moon (`horizons-sun-2026-12-23` vs `m6-epic2-planets-moon-retained:sun:2026-12-23`); downstream UI wiring (M6.5.3) should explicitly select the M6.2.2 adapter or suppress the legacy stub.
