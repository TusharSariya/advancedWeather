# M6.3.2 · Refresh native WeatherNext 3 for candidate sites

December 23, 2026 · [Issue #834](https://github.com/TusharSariya/advancedWeather/issues/834) · [Parent #819](https://github.com/TusharSariya/advancedWeather/issues/819) · [Upstream #828](https://github.com/TusharSariya/advancedWeather/issues/828) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `26c029db71c65e06d222a237627427ad6b0b73b1` (`origin/master`).
Cost: **$0 spend**, offline/local replay and synthetic fixture tests only, **0 live provider requests**, **0 live provider bytes**.

## Summary

M6.3.2 adds a bounded native WeatherNext 3 candidate-site refresh adapter (`avalon-wn3-refresh/v1`) wired through `ProviderCachePolicy` (`#828`). It selects bounded hourly UTC event windows (`1..360` lead hours) and named regional candidate-site cells (`st-johns`, `whitbourne`, or any canonical `res_0p1` cell index), preserves all 64 native ensemble member identities (`0..63` / `member-00..member-63`) across sites, fields, and leads, strictly separates descriptive summary statistics from native per-member trajectories, preserves exact missing mass (`k/64`) when any member is missing at any site, and never substitutes ensemble means.

## Inputs and dated references

| Input | Kind | Dates / Window (UTC) | Role in M6.3.2 |
|---|---|---|---|
| St. John's & Whitbourne anchors (`st-johns` cell `4956673`, `whitbourne` cell `4949464`) | Named `res_0p1` cell indices (no raw private coordinates) | `2026-12-23T21:00:00Z` to `2026-12-23T22:00:00Z` (`2026-12-23T17:30:00-03:30` to `18:30:00-03:30` NST) | Replay window (leads 27–28 from `2026-12-22T18:00:00Z` run) for positive 64-member replay, single-member removal, late receipt (`21:05Z` vs `21:00Z` cutoff), expiry, and corruption checks |
| Local retained M5 archive (`m5-wn3.sqlite`, read-only immutable) | Retained WeatherNext 3 archive (`evidence_kind="retained"`) | Init `2026-12-22T18:00:00Z`; readiness `2026-12-23T01:34:24.565Z`; full 360-lead receipt `2026-12-23T03:36:28.113539Z`; expires `2026-12-30T03:22:10Z` | Immutable read-only verification of all 8 canonical fields, 64 paired-complete members, unit checks, and `2026-12-23T02:00:00Z` early-cutoff exclusion (no raw values or private paths committed) |
| Distant event window fixture | Synthetic timing fixture | `2027-01-10T01:00:00Z` to `2027-01-10T02:00:00Z` (`2027-01-09T21:30:00-03:30` NST) | Out-of-horizon short-circuit (`0` fetches, explicit `next_useful_check` in UTC and `America/St_Johns`, no invented weather) |
| Boundary-overlap window fixture | Synthetic timing fixture | `2027-01-06T17:00:00Z` to `2027-01-06T19:00:00Z` (leads `359..361`) | Verifies partial boundary overlap marks lead `361` as `out_of_horizon` (`None`) without inventing out-of-range values |

No raw provider payloads, private coordinates, API keys, or personal database paths are committed to version control.

## Artifacts

- Refresh adapter and pure-stdlib retained replay reader: [`wn3_refresh.py`](../../../../../poc/map/server/avalon/wn3_refresh.py)
- Minimal read-only status route in [`routes.py`](../../../../../poc/map/server/avalon/routes.py):
  - `GET /avalon/wn3/refresh/status` (loopback, same-origin, no query parameters, `Cache-Control: no-store`; exposes contract defaults, canonical fields/units, public candidate site IDs, and M6 `$0` default / `$20` max cap only)
- Automated regression tests: [`test_wn3_refresh.py`](../../../../../poc/map/server/avalon/test_wn3_refresh.py)

## 64-member refresh contract (`avalon-wn3-refresh/v1`)

1. **Bounded event windows & coordinate-free site keys:**
   - `WN3EventWindow` enforces whole UTC hourly bounds and `1..360` hours (`MAX_LEAD_HOURS = 360`), exposes `in_horizon_leads`, `out_of_horizon_leads`, and `lead_range_boundary` (`within_horizon`, `partial_boundary_overlap`, `before_first_lead`, `beyond_horizon`).
   - `CandidateSite(site_id, cell_id)` accepts only safe lowercase identifiers and canonical `res_0p1` cell indices (`0 <= cell_id < 6_483_600`), producing coordinate-free cache footprints (`wn3-cell-{cell_id}-{site_id}`). Raw coordinate pairs/labels are rejected with `private_coordinates_forbidden`.
2. **All cache reads/writes/refreshes wired through `ProviderCachePolicy` (`#828`):**
   - `slice_cache_key` keys one 64-member slice per `(site, field, valid_start_utc, valid_end_utc, revision)` using `member_id="members-00-63"`.
   - `refresh_wn3_candidates` delegates single-flight deduplication, cache reuse, pre-network pricing/byte/request/USD/expiry/revocation rejection, and ADR 0001 `decision_cutoff_utc` filtering to `ProviderCachePolicy`.
   - `bounded_wn3_ceilings` defaults to `$0` USD and rejects ceilings above the M6 `$20` USD cap (`cost_ceiling_exceeds_m6_cap`).
3. **Member-identity & missing-mass invariant:**
   - Canonical member identities `0..63` (`member-00..member-63`) are enforced on encode and decode; missing, duplicate, or shuffled IDs fail with `invalid_member_identity`.
   - A member is paired-complete only when it holds a valid, finite, in-domain, eligible value across **every** requested site, field, and valid hour.
   - Missing mass is computed as an exact `Fraction(len(missing_member_ids), 64)` (`present_mass + missing_mass == 1`, `mass_conservation_ok=True`). Removing 1 member at 1 site yields `paired_complete_members=63`, `missing_member_ids=[k]`, `missing_mass="1/64"`, and exact gap details naming site, field, and UTC valid instant.
   - `ensemble_mean_substituted` is strictly `False`; payloads claiming substitution are rejected with `ensemble_mean_forbidden`.
4. **Strict separation of trajectories and descriptive statistics:**
   - `trajectories` stores un-imputed native per-member values (`None` when missing).
   - `statistics` carries `is_native_trajectory=False`, `role="descriptive_summary_only"`, `never_substitute_for_missing_members=True`, `present_mass`, `missing_mass`, `partial_sample_warning`, `complete_ensemble_mean` (set to `None` whenever any member is missing), and `mean_over_present_members_only` / `p10` / `p50` / `p90` / `spread_p90_p10`.
   - Every result carries `evidence_kind` (`provider`, `retained`, `simulation`, or `unknown`), `probability_claim_status="uncalibrated-withheld"`, and `silent_fallback_permitted=False`.
5. **Pure-stdlib immutable retained replay & baseline comparison:**
   - `read_retained_wn3_slice` opens owner-only (`0o600`) non-symlink retained SQLite v1 archives with `?mode=ro&immutable=1`, validates schema version, rights, expiry, readiness, band receipts against `decision_cutoff_utc`, canonical units, and exact `512`-byte float32 payload length (`struct.unpack('<128f', ...)`), with zero NumPy dependency.
   - `compare_with_pinned_baseline` compares paired-complete counts, exact missing-mass deltas, missing fields, revisions, receipts, and evidence kinds without exposing raw weather values.

## Comparison vs. pinned M5 replay

Baseline references: [`docs/experiments/m4/wn3-display/README.md`](../../../m4/wn3-display/README.md) (`#461` / `#633`) and [`docs/experiments/m6/3/1/README.md`](../1/README.md) (`#828`).

| Aspect | Pinned M5 replay (`m4/wn3/expanded.py`, `avalon/v4_cloud_inputs.py`) | M6.3.2 `wn3_refresh.py` (`#834`) |
|---|---|---|
| Scope | Read-only local query against imported `#737` archive (`m5-wn3.sqlite`, 2 town aliases) | Bounded event-window & named-cell refresh adapter wired through `ProviderCachePolicy` + pure-stdlib retained replay reader |
| Cache & budget gate | Separate manual acquisition ledger; no on-demand Avalon cache policy integration | Reuses private SQLite cache at `0` fetches, single-flight deduplication, pre-network unpriced/over-budget/expired/revoked rejection, `$0` default / `$20` M6 max cap |
| Runtime dependency | `ExpandedIndex.query` imports NumPy | Pure Python stdlib (`struct`) — works in the minimal FastAPI venv without NumPy |
| Missing-member handling | Masks missing slots; `v4_cloud_inputs` requires caller-supplied `member_masses` | Explicit `paired_complete_members`, `missing_member_ids`, exact `Fraction` `missing_mass` (`k/64`), per-gap site/field/UTC pinpointing, and hard rejection of `ensemble_mean_substituted=True` |
| Statistics separation | `wn_humidity.py` / display scripts compute means/quantiles separately | Enforced inline in output contract (`trajectories` vs. `statistics` with `complete_ensemble_mean=None` whenever `missing_member_count > 0`) |
| Distant/boundary events | Returns unavailable gap reasons | Short-circuits out-of-horizon windows with `0` fetches and `next_useful_check` in UTC & `America/St_Johns`; preserves partial overlap boundaries without inventing lead `> 360` data |
| Privacy & coordinate guards | `ExpandedIndex` stores native lat/lon axes inside private DB | Cache keys, footprints, metadata, and HTTP route reject raw coordinate pairs/labels and never expose DB paths or raw values |

## Verification results

All checks ran locally with zero live provider requests and zero spend:

| Command / Suite | Result |
|---|---|
| `poc.map.server.avalon.test_wn3_refresh` | **9 / 9 passed** (includes immutable local `m5-wn3.sqlite` replay) |
| `poc.map.server.avalon.test_provider_cache_policy` | **11 / 11 passed** |
| Combined `test_wn3_refresh` + `test_provider_cache_policy` | **20 / 20 passed** (0.485 s) |
| `avalon.test_v4_cloud_inputs` (via `uv run --offline --with numpy`) | **6 / 6 passed** (0.070 s) |

### Key acceptance test evidence

- **64-member slice replay & cache reuse:** Full 64-member deterministic slice across `st-johns` and `whitbourne` returned `paired_complete_members=64`, `missing_mass="0/1"`, `mass_conservation_ok=True`, separated `statistics` (`is_native_trajectory=False`), `evidence_kind="simulation"`, and `America/St_Johns` (`NST`) display fields. Repeating the request served 4/4 slices from SQLite with `network_fetches=0`.
- **Single-member removal (missing mass preserved, no mean substitution):** Removing `member-17` at `whitbourne` only produced `paired_complete_members=63`, `missing_member_ids=[17]`, `missing_mass="1/64"`, `present_mass="63/64"`, `trajectories["member-17"]["whitbourne"][field][t] is None`, intact `member-17` at `st-johns`, and `complete_ensemble_mean=None` with `partial_sample_warning=True` in `statistics`. Removing distinct members at both sites (`5` and `17`) yielded `62/64` and `missing_mass="1/32"`.
- **Single-flight concurrency:** Two concurrent threads for an identical slice executed `fetch_slice` exactly `1` time (`network_fetches` sum `= 1`, `shared_inflight` sum `= 1`).
- **Pre-network gates & ADR 0001 cutoff:** Unpriced transfer (`unpriced_transfer`), priced transfer under `$0` default (`cost_limit_exceeded`), expired request (`expired_request`), revoked provider (`rights_revoked`), and ceiling `> $20` (`cost_ceiling_exceeds_m6_cap`) were rejected pre-network with `0` fetches. A late receipt (`2026-12-23T21:05:00Z` vs `2026-12-23T21:00:00Z` cutoff) returned `unavailable` (`receipt_after_cutoff`) with `paired_complete_members=0`.
- **Missing, stale, corrupt & boundary cases:** Missing fields reported explicitly (`missing_fields`), expired slice marked `freshness_status="expired"` (`snapshot_expired`), malformed JSON rejected (`corrupt_payload`), wrong units rejected (`invalid_units`), out-of-domain values rejected (`invalid_value`), truncated member list rejected (`invalid_member_identity`), `ensemble_mean_substituted=True` rejected (`ensemble_mean_forbidden`), raw coordinates rejected (`private_coordinates_forbidden`), distant event short-circuited with `0` fetches + `next_check`, and `359..361` boundary overlap preserved lead `361` as `out_of_horizon`.
- **Local retained `m5-wn3.sqlite` immutable check:** Verified read-only (`?mode=ro&immutable=1`) across all 8 canonical fields for `2026-12-23T21:00:00Z..22:00:00Z` (`evidence_kind="retained"`, `paired_complete_members=64`, `missing_mass=0`, canonical units verified, DB path absent from serialized output). At cutoff `2026-12-23T02:00:00Z` (before band receipt `03:36Z`), returned `unavailable` (`receipt_after_cutoff`).
- **HTTP route check:** `GET /avalon/wn3/refresh/status` returned `200`, `Cache-Control: no-store`, clean schema metadata, `400` on query params, and `403` on cross-origin `Origin`.

## Limitations and evidence boundaries

- **No live GCS transfer executed:** Live WeatherNext 3 network fetching, Zarr/Blosc/CRC32C shard range streaming, and actual billing reconciliation remain gated behind explicit spend approval and transport wiring; this PR delivers the bounded refresh adapter, cache/budget gate integration, slice validation contract, and immutable retained replay reader at **$0 spend**.
- **Retained archive covers two public anchors and one initialization run:** `m5-wn3.sqlite` currently stores `st-johns` and `whitbourne` from run `2026-12-22T18:00:00Z` (expires `2026-12-30T03:22:10Z`), with `release=None` (unknown provider release timestamp).
- **Retained DB path check rejects symlinks:** Callers passing temporary directory paths on macOS should resolve symlinks (e.g., `Path.resolve()`), matching the strict non-symlink policy in `m4/wn3/expanded.py`.
- **No probability claims:** All outputs carry `probability_claim_status = "uncalibrated-withheld"` per [ADR 0002](../../../../decisions/0002-provider-fidelity.md).

## Handoff notes for downstream tasks

- **M6.3.4 (`#838`, regional refresh verification / integration):** Pass `bounded_wn3_ceilings(...)` and `ProviderCachePolicy` into `refresh_wn3_candidates(...)`; inspect `cache.slices`, `member_identity.missing_mass`, `missing_fields`, and `next_check` directly. Use `compare_with_pinned_baseline(candidate, baseline)` to record deltas against `read_retained_wn3_slice(...)` without logging raw provider payloads.
- **M6.5.2 (`#842`, live V4 observing plan / comparison):** Consume only `trajectories["member-XX"]` (never `statistics`) for paired joint site-by-time evaluations, keep `member_identity.missing_mass` un-renormalized as explicit unknown/missing mass, propagate `evidence_kind` and `probability_claim_status="uncalibrated-withheld"`, and surface `next_check` for out-of-horizon events.

## Reproduction commands

Run from the repository root (using a Python 3.14 environment with FastAPI/httpx installed for the first command, and `uv` offline with NumPy for the second):

```sh
# 1. M6.3.2 WN3 refresh adapter + M6.3.1 provider cache policy tests
PYTHONPATH=poc/map/server <server-venv>/bin/python \
  -B -m unittest -v \
  poc.map.server.avalon.test_wn3_refresh \
  poc.map.server.avalon.test_provider_cache_policy

# 2. Existing V4 cloud inputs regression tests (requires numpy)
PYTHONPATH=poc/map/server uv run --offline --with numpy python \
  -B -m unittest -v avalon.test_v4_cloud_inputs

# 3. Whitespace and diff hygiene
git diff --check 26c029db71c65e06d222a237627427ad6b0b73b1..HEAD
```
