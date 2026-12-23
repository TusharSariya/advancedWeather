# M6.3 · Refresh weather only for the selected plan

December 23, 2026 · [Epic #819](https://github.com/TusharSariya/advancedWeather/issues/819) · Base commit `bf8236bd59f9ee936d1f39961ff6c76218a667b5` (`origin/master`)

Cost: **$0 spend**, offline/local synthetic fixtures and read-only immutable local replay only, **0 live provider requests**, **0 live provider bytes**.

## Summary

Epic M6.3 delivers and integrates four Avalon modules that refresh weather strictly for the selected observing plan through one shared private SQLite database (`WAL`, directory mode `0o700`, file mode `0o600`), with zero weather downloads for distant events, explicit `America/St_Johns` next-check scheduling, preserved 64-member WeatherNext 3 identity and missing mass, bounded HRDPS cycle-rollover refresh, and strict [ADR 0001](../../../decisions/0001-forecast-availability.md) and [ADR 0002](../../../decisions/0002-provider-fidelity.md) enforcement.

This report records the combined epic integration verification in [`test_m6_epic3_integration.py`](../../../../poc/map/server/avalon/test_m6_epic3_integration.py) alongside all four merged child task reports. No existing production module required modification.

## Linked child reports

| Task | Issue | PR | Module | Report | Status |
|---|---|---|---|---|---|
| M6.3.1 · Provider coverage index and private cache policy | [#828](https://github.com/TusharSariya/advancedWeather/issues/828) | #854 | [`provider_cache_policy.py`](../../../../poc/map/server/avalon/provider_cache_policy.py) | [M6.3.1 Report](1/README.md) | Merged on `origin/master` |
| M6.3.2 · Refresh native WeatherNext 3 for candidate sites | [#834](https://github.com/TusharSariya/advancedWeather/issues/834) | #859 | [`wn3_refresh.py`](../../../../poc/map/server/avalon/wn3_refresh.py) | [M6.3.2 Report](2/README.md) | Merged on `origin/master` |
| M6.3.3 · Refresh HRDPS layers through the available forecast | [#835](https://github.com/TusharSariya/advancedWeather/issues/835) | #860 | [`hrdps_refresh.py`](../../../../poc/map/server/avalon/hrdps_refresh.py) | [M6.3.3 Report](3/README.md) | Merged on `origin/master` |
| M6.3.4 · Schedule the next useful weather check | [#838](https://github.com/TusharSariya/advancedWeather/issues/838) | #865 | [`weather_check_schedule.py`](../../../../poc/map/server/avalon/weather_check_schedule.py) | [M6.3.4 Report](4/README.md) | Merged on `origin/master` |

## Integration test inputs and evidence separation

| Input | Evidence kind | Window / Reference (UTC) | Purpose in combined test |
|---|---|---|---|
| Public regional candidate sites (`st-johns`, `whitbourne`) | Named public footprints (no private coordinates) | Cell IDs `4956673` / `4949464` | Shared cache keys and HTTP route tests without exposing raw coordinates |
| Distant eclipse windows (`2027-08-02` & `2027-01-20`) | `simulation` (timing fixture) | Checked `2026-12-23T21:00:00Z` (`NST -03:30`) | Proves 0 weather downloads (`_explode` spy callbacks), exact `NDT -02:30` (`2027-07-18T06:30:00-02:30`) and `NST -03:30` (`2027-01-04T22:00:00-03:30`) entry checks, and `ovation` exclusion |
| Entering-range progression (`jan-2027-plan`) | `simulation` (injected transport) | Event `2027-01-03T18:00Z..19:00Z` checked at `-30d`, `-10d`, `-24h`, and after DB reopen | Proves `distant` → `overlapping` (WN3 63/64 missing mass `1/64`, HRDPS 0 fetches) → `in_range` (WN3 + HRDPS cycle rollover `12Z` lead 30 + `06Z` lead 37) → repeat & restart reuse (0 fetches) |
| Local retained M5 archive (`m5-wn3.sqlite`, read-only immutable) | `retained` | Init `2026-12-22T18:00:00Z`; valid `2026-12-23T21:00Z..22:00Z`; cutoff `21:00Z` vs early `02:00Z` | Verifies immutable `?mode=ro&immutable=1` replay, all 8 canonical fields, 64 paired-complete members, early-cutoff exclusion (`receipt_after_cutoff`), and zero DB path leakage |
| Deterministic 64-member baseline fixture | `simulation` | Same window (`2026-12-23T21:00Z..22:00Z`) | CI-safe baseline comparison even when local `m5-wn3.sqlite` is absent (`paired_complete_members_delta = -1`, `missing_mass_delta_exact = "1/64"`) |

Provider/retained evidence (`evidence_kind="retained"`) and synthetic injected evidence (`evidence_kind="simulation"`) remain strictly separated in every result and comparison envelope. No raw provider payloads, API keys, private coordinates, or private database paths are committed to version control.

## Combined integration verification results

All suites ran locally on Python 3.14 (`advancedWeather-M4/poc/map/server/.venv/bin/python`) with zero live network calls and zero spend:

| Test suite | Tests | Result |
|---|---|---|
| `poc.map.server.avalon.test_m6_epic3_integration` (new combined test) | 7 | **7 / 7 passed** |
| `poc.map.server.avalon.test_provider_cache_policy` (M6.3.1) | 11 | **11 / 11 passed** |
| `poc.map.server.avalon.test_wn3_refresh` (M6.3.2, includes local immutable `m5-wn3.sqlite`) | 9 | **9 / 9 passed** |
| `poc.map.server.avalon.test_hrdps_refresh` (M6.3.3) | 9 | **9 / 9 passed** |
| `poc.map.server.avalon.test_weather_check_schedule` (M6.3.4) | 9 | **9 / 9 passed** |
| **Combined total** | **45** | **45 / 45 passed** (1.075 s) |

### Acceptance checks demonstrated together

1. **Private SQLite reuse and single-flight concurrency (`test_concurrent_identical_reads_share_single_fetch_and_private_wal`):**
   - Private state directory mode `0o700`, SQLite file mode `0o600`, `PRAGMA journal_mode == "wal"`.
   - 8 barrier-synchronized threads calling `ProviderCachePolicy.get_or_fetch` for the same canonical key executed the fetch callback **exactly 1 time** (7 waiting/cached reads, repeat read `network_fetches=0`).
   - 4 barrier-synchronized threads calling `refresh_wn3_candidates` for the same slice executed `fetch_slice` **exactly 1 time**.
   - Reopening a fresh `ProviderCachePolicy` instance against the same SQLite path served cached WN3 and HRDPS entries with `network_fetches=0`.
2. **Distant eclipse zero-download guarantee (`test_distant_eclipse_zero_downloads_and_exact_next_check_nst_ndt`):**
   - Exploding spy callbacks for WN3, HRDPS, and OVATION were never invoked (`network_fetches=0`, `network_attempts=0`).
   - `state="distant"`, `download_permitted=False`, `invented_weather=False`, `silent_fallback_permitted=False`, `ovation` excluded for non-aurora event.
   - Exact `America/St_Johns` entry times verified across both DST regimes: `2027-07-18T06:30:00-02:30` (`NDT`) and `2027-01-04T22:00:00-03:30` (`NST`).
3. **Entering range bounded WN3 + HRDPS refresh (`test_entering_range_shared_db_reuse_wn3_missing_mass_and_hrdps_rollover`):**
   - `-30d` (`distant`): 0 WN3 fetches, 0 HRDPS fetches.
   - `-10d` (`overlapping`): bounded WN3 refresh with member `17` dropped at `whitbourne` preserved `paired_complete_members=63`, `missing_mass="1/64"`, `ensemble_mean_substituted=False`, `statistics["is_native_trajectory"]=False`, and `complete_ensemble_mean=None`; HRDPS stayed `distant` (0 fetches).
   - `-24h` (`in_range`): both providers refreshed into the **same** private SQLite DB. Partial newer HRDPS `12Z` cycle (leads `0..30`) supplied `18:00Z` (lead `30`) while unpublished `19:00Z` rolled over transparently to `06Z` (lead `37`, `rollover_slots=1`).
   - Final published HRDPS lead boundary: lead `48` returned `available`, lead `49` returned `unavailable` (`beyond_final_published_lead`), and `hrdps_next_useful_check` accurately distinguished `estimated_release_elapsed_not_sla` vs. `estimated_from_cycle_cadence_not_sla`.
   - Precipitation negative-rate guard (`compute_precip_step`): accumulation reset (`0.2 < 1.5`) returned `status="unavailable"` (`non_monotonic_accumulation_reset`, `rate_mm_per_hour=None`); missing prior accumulation returned `unavailable` (`step_mm=None`).
4. **Budget ceiling and pre-network admission gates (`test_budget_ceilings_unpriced_expired_and_revoked_rejected_pre_network`):**
   - Default `$0` USD ceiling rejected priced transfer (`cost_limit_exceeded`, 0 fetches).
   - Unpriced transfer rejected (`unpriced_transfer`, 0 fetches).
   - Ceiling `$25` rejected above the M6 `$20` max cap (`cost_ceiling_exceeds_m6_cap`).
   - Configured `$20` cap admitted `$12` (1 fetch) and rejected subsequent `$10` pre-network (`cost_limit_exceeded`, cumulative fetches stayed 1).
   - Expired transfer request (`expired_request`) and revoked provider (`rights_revoked`) rejected pre-network (0 fetches).
5. **Expired source, ADR 0001 cutoff, and no stale recommendation surviving (`test_expired_source_adr0001_cutoff_and_no_stale_recommendation_survives`):**
   - When a newer revision (`rev-newer-expired`) superseded an older still-valid revision (`rev-older-still-valid`), offline replay flagged `wn3` in `expired_providers` with `snapshot_age.expired=True`, `age_human="3h 15m"`, and `received_local.iso="2026-12-23T14:30:00-03:30"` (`NST`), and never silently fell back to the older valid revision.
   - Online check with no replacement transport returned `state="stale"` (never `in_range`) with `silent_fallback_permitted=False`.
   - Uncached HRDPS stayed `state="unavailable"`, `reason="missing"`.
   - ADR 0001 horizon freeze (`decision_cutoff_utc < now_utc`) held an otherwise-near event at `state="distant"` with 0 fetches.
   - Late receipt (`21:05Z` vs `21:00Z` cutoff) returned `unavailable` (`receipt_after_cutoff`, `payload=None`) at `21:00Z` and became queryable at `21:10Z`.
6. **Comparison vs. pinned M5 replay (`test_m5_replay_comparison_deterministic_and_immutable_local`):**
   - Compared simulated 63/64 candidate against both the deterministic 64/64 baseline and local retained immutable `m5-wn3.sqlite` (`evidence_kind="retained"` vs `"simulation"`, `paired_complete_members_delta=-1`, `missing_mass_delta_exact="1/64"`, zero DB path leakage).
   - Early cutoff `2026-12-23T02:00:00Z` against `m5-wn3.sqlite` returned `unavailable` (`receipt_after_cutoff`).
   - `compare_schedule_with_pinned_replay` confirmed `pinned_replay_issue=739`, `silent_fallback_permitted=False`, and `probability_claim_status="uncalibrated-withheld"`.
7. **Combined Avalon HTTP route surface (`test_all_epic3_http_routes_and_privacy_guards`):**
   - `GET /avalon/provider-cache/policy`, `GET /avalon/wn3/refresh/status`, `GET /avalon/hrdps/layers`, and `POST /avalon/weather/check-schedule` all returned `200`, `Cache-Control: no-store`, no private DB paths, `400` on invalid/query/coordinate inputs, and `403` on cross-origin `Origin`.

## Comparison vs. pinned M5 replay

Baseline reference: [`docs/experiments/m5/v4/replay/README.md`](../../m5/v4/replay/README.md) (`#739`).

| Capability | Pinned M5 replay (`#739`) | Combined M6.3 stack (`#819`) |
|---|---|---|
| On-demand refresh & cache reuse | Separate manual M4 cache/budget DB and fixed replay | One shared private SQLite WAL DB (`0o700`/`0o600`), 0-fetch repeat reuse, single-flight dedup |
| Distant event handling | Fixed pinned window; no entry scheduler | `state="distant"`, 0 downloads, exact UTC + `America/St_Johns` (`NST`/`NDT`) next check |
| Ensemble identity & missing mass | Masked slots; NumPy-dependent reader | Pure-stdlib retained replay + exact `Fraction` `missing_mass` (`k/64`), no mean substitution |
| HRDPS cycles & precipitation | Fixed `00Z`/`18Z` run constants | Multi-cycle rollover, lead 48/49 boundary guard, non-negative precipitation step guard |
| Expired/stale source behavior | Generic unavailable message | Latest-eligible-slot deduplication; expired newer revision never falls back to older valid revision |
| Spend & privacy controls | Free-only booleans | Pre-network `$0` default / `$20` max cap, unpriced/expired/revoked rejection, coordinate rejection |
| Calibration / probability claims | Uncalibrated | Explicitly tagged `probability_claim_status="uncalibrated-withheld"` per [ADR 0002](../../../decisions/0002-provider-fidelity.md) |

## Decisions and unresolved risks (ADR 0002)

### Settled decisions in M6.3

- **One durable cache/admission gate:** All M6.3 provider refreshes route through `ProviderCachePolicy` (`#828`), keeping request/byte/micro-USD ledgers durable across restarts and refusing silent fallbacks.
- **Strict evidence labeling:** Every payload and comparison preserves `evidence_kind` (`provider`, `retained`, `simulation`, `unknown`), `silent_fallback_permitted=False`, and `probability_claim_status="uncalibrated-withheld"`.
- **No unverified percentage claims:** Descriptive statistics are separated structurally from native per-member trajectories, and `complete_ensemble_mean` is suppressed whenever any member is missing.
- **Default `$0` spend ceiling:** Priced WeatherNext 3 requests require explicit caller authorization up to the `$20` M6 max cap and remain blocked pre-network by default.

### Unresolved risks and limitations

- **No live network fetches executed:** Live GCS WeatherNext 3 Zarr/Blosc/CRC32C streaming and live ECCC `dd.weather.gc.ca` GRIB2 transport wiring remain gated behind explicit transport implementation and spend authorization. Real transport callbacks must enforce streaming byte limits, deadlines, TLS verification, and redirect bans.
- **In-process single-flight coalescing only:** `_InFlight` deduplicates concurrent callers within one Python process; cross-process callers serialize safely via SQLite `BEGIN IMMEDIATE` without event coalescing.
- **Retained M5 archive coverage:** Local `m5-wn3.sqlite` covers two public anchors (`st-johns`, `whitbourne`) for a single initialization run (`2026-12-22T18:00:00Z`, expires `2026-12-30T03:22:10Z`) with `release=None` (unknown provider release timestamp).
- **HRDPS low/mid/high cloud & latency heuristic:** Retained M5 `18Z` metadata contains `TCDC` only (`LCDC`/`MCDC`/`HCDC` tested synthetically). `HRDPS_ESTIMATED_RELEASE_DELAY_HOURS = 3` is a historical cadence heuristic, not a verified ECCC publication SLA.
- **Minor `ResourceWarning`s in test logs:** Existing FastAPI/Pydantic/SQLite teardown emits benign `ResourceWarning`s during `test_provider_cache_policy` (no test failures).
- **Field calibration pending:** No field observing log validation or calibrated probability claims are included in M6.3 (optional for `#819`).

## Reproduction commands

Run from the repository root:

```sh
# 1. Combined M6.3 epic integration suite + all 4 child suites (offline, $0 spend)
PYTHONPATH=poc/map/server /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest -v \
  poc.map.server.avalon.test_m6_epic3_integration \
  poc.map.server.avalon.test_provider_cache_policy \
  poc.map.server.avalon.test_wn3_refresh \
  poc.map.server.avalon.test_hrdps_refresh \
  poc.map.server.avalon.test_weather_check_schedule

# 2. Whitespace and diff hygiene against origin/master
git diff --check origin/master..HEAD
```
