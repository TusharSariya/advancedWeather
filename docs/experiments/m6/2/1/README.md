# M6.2.1 · Index upcoming events by date and location

December 23, 2026 · [Issue #827](https://github.com/TusharSariya/advancedWeather/issues/827) · [Parent #818](https://github.com/TusharSariya/advancedWeather/issues/818) · [Upstream M6.1.1 (#822)](https://github.com/TusharSariya/advancedWeather/issues/822) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `8414b3aa40731499f852c19f50dca98ae1ba9e5f` (`origin/master`).
Cost: **$0 spend**, offline/local inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.2.1 extends Avalon's dated single-record event catalogue (`event_catalogue.py`) into a multi-edition, date-and-location event index (`avalon-event-index/v1`) exposed through loopback-guarded `GET` and `POST /avalon/events/query` endpoints. It adds canonical event IDs, provider IDs/editions/revisions, strict ADR 0001 decision-cutoff filtering and deduplication, explicit `empty_search` vs `coverage_missing` / `coverage_partial` / `stale` / `expired` status distinction, per-site horizon intersection returning UTC and `America/St_Johns` visibility intervals with bearings and source dates, and a plugin adapter registry (`EventAdapter` / `EventAdapterRegistry`) for M6.2.2–M6.2.6 (`#829`–`#833`).

## Artifacts

- New index & adapter registry module (stdlib + sibling `avalon` modules): [`event_index.py`](../../../../../poc/map/server/avalon/event_index.py)
- Non-breaking category mapping extension in [`event_catalogue.py`](../../../../../poc/map/server/avalon/event_catalogue.py) (`EVENT_CATEGORY_MAP`, `event_category()`; legacy 8-value `EVENT_CLASSES` unchanged)
- Query endpoints in [`routes.py`](../../../../../poc/map/server/avalon/routes.py):
  - `GET /avalon/events/query` (loopback, `sec-fetch-site`, `Origin` guard, `no-store`, comma-separated or repeated `category`/`site_ids`/`evidence_kinds`, rejects forbidden coordinate fields and naive/ambiguous timestamps)
  - `POST /avalon/events/query` (same-origin loopback JSON, max 8,192 bytes, duplicate-key rejection, `no-store`)
- Regression test suite: [`test_event_index.py`](../../../../../poc/map/server/avalon/test_event_index.py)

## Inputs and dated references

| Input | Kind | Dates / Window (UTC) | Observed index outcome |
|---|---|---|---|
| St. John's & Whitbourne anchors (`st-johns`, `whitbourne`) | Public synthetic town anchors (`event_geometry.PUBLIC_SITES`) | Replay cutoff `2026-12-23T21:00:00Z` (and `2026-12-23T01:00:00Z` for Dec 23 00–03Z window) | Used across all two-site visibility, missing-horizon, and negative-case tests; no private locations committed |
| Bundled Horizons `sun` / `moon` (`m4.sky`, `DE441`, v1.2) | Retained computed reference (`evidence_kind: "retained"`) | Valid `2026-12-23T00:00:00Z` to `03:00:00Z`; received `2026-12-22T18:11:13.969998Z` (`sun`) / `14.868554Z` (`moon`); expires `2026-12-29T18:11:12.862712Z` | At `decision_cutoff=2026-12-23T01:00:00Z`, `as_of=2026-12-23T21:00:00Z`: `status: "ok"`, 2 eligible events, 4 bearings per site, `horizon_status: "unknown"`, `visibility_status: "unknown"`. At `as_of=2026-12-30T00:00:00Z`: `status: "expired"`, 0 eligible, 2 in `unavailable_events` (`snapshot_expired`) |
| Bundled Horizons `jupiter` (`m4.sky`, `jup365_merged`, v1.2) | Retained computed reference (`evidence_kind: "retained"`, `expires_utc: None`) | Valid `2027-01-10T00:00:00Z` to `05:00:00Z` (30-min cadence); received `2026-12-21T18:19:34.656228Z` | At `decision_cutoff=2026-12-23T21:00:00Z`: `status: "stale"`, 0 eligible, 1 in `unavailable_events` (`missing_expires`) — consistent with M6.1.1 (`#822`) |
| Bundled M5 synthetic fixtures (`#709`, `#711`, `#712`, `#710`) | Simulation (`evidence_kind: "simulation"`) | Eclipse `2026-12-24T17:58Z..18:06Z`, objects `2027-01-10..12`, occultation/pass `2027-01-10T01:00Z..02:00Z`, aurora `2027-01-10T22:00Z..23:10Z` | Always labeled `evidence_kind: "simulation"`; never silently returned when `evidence_kinds` excludes `"simulation"` |
| Multi-edition cutoff & horizon fixtures (`test_event_index.py`) | Synthetic regression fixtures | Cutoff `2026-12-23T21:00:00Z`; midnight-crossing track `2026-12-24T02:00Z..05:00Z` (`2026-12-23T22:30..2026-12-24T01:30 NST`) | Verified deterministic dedup (`v1` superseded, `v2` winner, `v3` excluded `receipt_after_cutoff`), expired-latest non-fallback, and per-site horizon intersection |

## Index schema and status contract

- **Categories (`CATEGORIES`):** `planets`, `moon_dark_sky`, `eclipse`, `meteor_shower`, `deep_sky`, `custom`, `comet`, `occultation`, `satellite_pass`, `aurora`.
- **Evidence kinds (`EVIDENCE_KINDS`):** `provider`, `retained`, `simulation`, `unknown` (matching `observing_plan.py`).
- **Event edition fields (`EventEdition`):** `event_id`, `title`, `summary`, `category`, `provider_id`, `provider_edition`, `revision`, `revision_seq`, `release_utc`, `received_utc`, `valid_start_utc`, `valid_end_utc`, `expires_utc`, `source_date`, `evidence_kind`, `target_id`, `tags`, `site_ids`, `content_sha256`, `attribution`, `attribution_note`, `sky_tracks`, `plan_kinds`, `metadata`.
- **Deduplication & ADR 0001 cutoff ordering:**
  1. Editions with `missing_receipt`, `receipt_after_cutoff`, `release_after_cutoff`, or `clock_conflict` (`release_utc > received_utc`) are excluded **before** winner selection and logged in `deduplication.excluded_editions`.
  2. Remaining editions sharing `event_id` are ranked deterministically by `(received_utc, release_utc, revision_seq, provider_edition, revision, provider_id, content_sha256)`.
  3. The single winner is checked for `evidence_unknown`, `snapshot_expired` (`expires_utc <= as_of_utc`), or `missing_expires` (`expires_utc is None`). If the latest pre-cutoff edition is expired or stale, it moves to `unavailable_events` rather than silently falling back to an older edition.
- **Query status codes (`QUERY_STATUSES`):**
  - `ok`: ≥1 eligible deduplicated event and requested window/category/sites fully covered.
  - `empty_search`: active coverage covers the requested window, category, and sites, with zero matching events.
  - `coverage_partial`: part of the requested window or site list lacks active coverage (`uncovered_gaps` / `missing_sites` populated).
  - `coverage_missing`: no coverage spans match the requested window, category, site, plan kind, or evidence kind.
  - `stale`: matching event or coverage span lacks expiry verification (`missing_expires`).
  - `expired`: matching event or coverage span has `expires_utc <= as_of_utc`.
- **Per-site horizon intersection (`intersect_site_horizon`):**
  - Computes per-site `visibility_intervals` (UTC + `America/St_Johns`, `crosses_local_midnight`, azimuth/altitude bearings, 8-point compass points, `duration_seconds`, and `source_dates`).
  - Linearly interpolates altitude crossings only between known adjacent samples; never interpolates across `unknown` gaps.
  - Missing track, missing horizon profile, empty profile, or mismatched `horizon.site_id` stays explicitly `unknown` (`visibility_intervals: []`) and never borrows geometry from another site.
  - Supports azimuth wrap-around sectors crossing true north (e.g., `315°`–`45°`) and configurable `min_horizon_clearance_deg`.
- **Guardrails:** `silent_fallback_permitted` is always `False`; `probability_claim_status` is always `"none"` (no uncalibrated trip-success probability claims per ADR 0002).

## Adapter registration API for M6.2.2–M6.2.6 (#829–#833)

Class-specific adapters implement the `EventAdapter` protocol and register on `EventIndex` (or `EventAdapterRegistry`) without editing core indexing, cutoff filtering, or deduplication logic:

```python
from poc.map.server.avalon.event_index import (
    CoverageSpan, EventEdition, EventIndex, HorizonProfile,
)

class MyClassAdapter:
    provider_id = "my-source"
    categories = ("planets",)       # subset of CATEGORIES
    evidence_kind = "provider"      # provider | retained | simulation | unknown

    def coverage(self) -> list[CoverageSpan]:
        ...

    def editions(self, *, start_utc, end_utc, decision_cutoff_utc,
                 site_ids, plan_kind, as_of_utc) -> list[EventEdition]:
        ...

    # Optional: supply site-specific horizon profiles
    def horizon_profile(self, site_id: str, *, as_of_utc: str) -> HorizonProfile | None:
        return None
```

Register with `index.register_adapter(MyClassAdapter())`. Duplicate `provider_id` registrations and invalid categories/evidence kinds raise `EventIndexError`. Exceptions thrown by an adapter during `coverage()` or `editions()` are isolated and recorded in `coverage.adapter_errors` without crashing healthy adapters or falling back to fixtures.

## Comparison vs. pinned M5 catalogue and replay (`#739`)

| Aspect | Pinned M5 (`event_catalogue.py` / `#739`) | M6.2.1 (`event_index.py` / `#827`) |
|---|---|---|
| Query granularity | Single `(site, event, evidence, selected, cutoff)` lookup | Range query by `q`, `category`/`categories`, `start_utc`, `end_utc`, `decision_cutoff_utc`, `site_ids`, `plan_kind`, `evidence_kinds` |
| Multi-edition deduplication | Single record per call; aurora only checked two hardcoded revisions | General ADR 0001 multi-edition dedup by `event_id` with deterministic tie-breaking, exclusion audit, and no expired-latest fallback |
| Empty vs missing coverage | Returns `status: "unavailable"` with text reason | Distinct `empty_search`, `coverage_missing`, `coverage_partial`, `stale`, and `expired` statuses with explicit `uncovered_gaps`, `missing_categories`, and `missing_sites` |
| Per-site horizon intersection | Separate call to `geometry.horizon_trace` for single bearing | Integrated per-site track-vs-horizon intervals (UTC + `America/St_Johns`), wrap-around north sectors, gap-safe splitting, and strict unknown retention |
| Provider extensibility | Hardcoded functions per event class | `EventAdapter` protocol + `EventAdapterRegistry` with per-adapter error isolation |
| Endpoints | `GET /avalon/events` (retained untouched) | Adds `GET` and `POST /avalon/events/query` with loopback, `Origin`, `sec-fetch-site`, RFC 3339 offset, and private-coordinate guards |
| M5 backwards compatibility | Existing routes & `EVENT_CLASSES` (8 values) | Preserved untouched; verified all existing catalogue/geometry/plan/history/timeline/eclipse/object/brief/aurora tests pass |

Baseline M5 replay reference (`#739` / `#777`) remains unchanged as documented in [`docs/experiments/m6/1/1/README.md`](../../1/1/README.md) and [`docs/experiments/m5/v4/replay/README.md`](../../../m5/v4/replay/README.md).

## Verification results

All checks ran locally with zero network access and zero spend:

| Command / Suite | Result |
|---|---|
| `test_event_index`, `test_event_catalogue`, `test_event_geometry`, `test_observing_plan` | **35 / 35 passed** (0.146 s) |
| `test_recheck_history`, `test_timeline_index`, `test_observing_methods`, `test_eclipse_geometry`, `test_object_geometry`, `test_brief_events`, `test_aurora_geometry` | **47 / 47 passed** (0.007 s) |
| Negative route tests (`GET` & `POST /avalon/events/query`) | Verified 400 on naive timestamps, ambiguous DST fall-back (`2026-11-01T01:30:00`), nonexistent spring-forward (`2026-03-08T02:30:00`), unknown site/category/plan_kind, private coordinate keys (`latitude`, value not echoed), raw coordinate pair in `q`, malformed JSON, duplicate JSON keys; 413 on oversized POST; 403 on `sec-fetch-site: cross-site` and mismatched `Origin` |

Negative checks on `default_event_index()`:

- `moon_dark_sky` (`2026-12-23T00:00Z..03:00Z`, `cutoff=01:00Z`, `as_of=21:00Z`, `retained`) → `status: "ok"`, `horizons-moon-2026-12-23` and `horizons-sun-2026-12-23`, both sites `visibility_status: "unknown"` (no fabricated horizon).
- `moon_dark_sky` (`as_of=2026-12-30T00:00Z`, `retained`) → `status: "expired"`, 0 eligible events, 2 `unavailable_events` (`snapshot_expired`).
- `planets` (`2027-01-10T00:00Z..05:00Z`, `cutoff=2026-12-23T21:00Z`, `retained`) → `status: "stale"`, 0 eligible events, `horizons-jupiter-2027-01-10` in `unavailable_events` (`missing_expires`).
- `eclipse` (`2026-12-24T17:58Z..18:06Z`, `evidence_kinds=["provider"]`) → `status: "coverage_missing"`, 0 eligible events (no silent fallback to simulation fixture).

## Limitations and evidence boundaries

- **No live provider feeds or DEM horizons wired by default:** `default_event_index()` registers only local bundled `m4.sky` Horizons references (`retained`) and M5 synthetic fixtures (`simulation`), with no fabricated horizon profiles. Real horizon profiles and live/cached provider editions arrive in downstream M6.2/M6.3 issues.
- **No field calibration or probability claims:** `probability_claim_status` is fixed to `"none"`; computed ephemeris and simulation outputs do not measure weather skill or trip-success probability.
- **In-memory index store:** `EventIndex` is stateless across server restarts; persistence/caching of fetched provider editions is left to adapter/collector issues.

## Handoff notes

- **M6.2.2 (`#829`) — Planets, Moon phases & dark sky:** Implement an `EventAdapter` for `categories=("planets", "moon_dark_sky")` supplying dated rise/set/dark-window tracks with explicit `expires_utc` to supersede the stale bundled `jupiter` reference.
- **M6.2.3 (`#830`) — Solar & lunar eclipses:** Register an `eclipse` adapter returning site-specific contact editions and tracks (distinct for `st-johns` vs `whitbourne`).
- **M6.2.4 (`#831`) — Meteor showers, deep sky & custom:** Register `meteor_shower`, `deep_sky`, and `custom` adapters (keep private user coordinates out of `EventQuery`/`metadata`).
- **M6.2.5 (`#832`) — Comets, occultations & illuminated passes:** Register `comet`, `occultation`, and `satellite_pass` adapters with fractional UTC timestamps (`_format_utc` preserves microseconds).
- **M6.2.6 (`#833`) — Aurora around forecast validity:** Register an `aurora` adapter mapping forecast editions directly into `EventEdition` with strict `release_utc`, `received_utc`, and `expires_utc` so late oval updates are excluded by `deduplicate_editions`.
- **M6.3.4 (`#838`) & M6.4.3 (`#840`):** Attach qualified per-site `HorizonProfile` records (via `register_horizon()` or adapter `horizon_profile()` hook) so `unknown` horizons resolve to measured terrain intervals.
- **M6.5.1 (`#837`) & M6.6.1 (`#843`):** Reuse `GET`/`POST /avalon/events/query` and `status` / `deduplication` / `silent_fallback_permitted` assertions in end-to-end replay and release verification.

## Reproduction commands

Run from `/Users/tusharsariya/Projects/advancedWeather-827-m6` (or the repository root):

```sh
# 1. Event index + catalogue + geometry + observing plan suites
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest poc.map.server.avalon.test_event_index \
  poc.map.server.avalon.test_event_catalogue \
  poc.map.server.avalon.test_event_geometry \
  poc.map.server.avalon.test_observing_plan -v

# 2. Related Avalon geometry & timeline suites
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest poc.map.server.avalon.test_recheck_history \
  poc.map.server.avalon.test_timeline_index \
  poc.map.server.avalon.test_observing_methods \
  poc.map.server.avalon.test_eclipse_geometry \
  poc.map.server.avalon.test_object_geometry \
  poc.map.server.avalon.test_brief_events \
  poc.map.server.avalon.test_aurora_geometry -v

# 3. Inspect default_event_index() outputs on bundled local references
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python -c "
from poc.map.server.avalon.event_index import default_event_index, EventQuery
idx = default_event_index()
for label, kw in [
    ('moon_dark_sky_2026_12_23', dict(start_utc='2026-12-23T00:00:00Z', end_utc='2026-12-23T03:00:00Z', decision_cutoff_utc='2026-12-23T01:00:00Z', as_of_utc='2026-12-23T21:00:00Z', categories=('moon_dark_sky',), evidence_kinds=('retained',))),
    ('moon_dark_sky_expired_2026_12_30', dict(start_utc='2026-12-23T00:00:00Z', end_utc='2026-12-23T03:00:00Z', decision_cutoff_utc='2026-12-23T01:00:00Z', as_of_utc='2026-12-30T00:00:00Z', categories=('moon_dark_sky',), evidence_kinds=('retained',))),
    ('jupiter_2027_01_10_retained', dict(start_utc='2027-01-10T00:00:00Z', end_utc='2027-01-10T05:00:00Z', decision_cutoff_utc='2026-12-23T21:00:00Z', categories=('planets',), evidence_kinds=('retained',))),
    ('eclipse_provider_only', dict(start_utc='2026-12-24T17:58:00Z', end_utc='2026-12-24T18:06:00Z', decision_cutoff_utc='2026-12-23T21:00:00Z', categories=('eclipse',), evidence_kinds=('provider',))),
]:
    r = idx.query(EventQuery(**kw))
    print(label, r['status'], [e['event_id'] for e in r['events']], [(e['event_id'], e['eligibility']['status']) for e in r['unavailable_events']])
"
```
