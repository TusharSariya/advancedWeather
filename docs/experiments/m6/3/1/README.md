# M6.3.1 · Provider coverage index and private cache policy

December 23, 2026 · [Issue #828](https://github.com/TusharSariya/advancedWeather/issues/828) · [Parent #819](https://github.com/TusharSariya/advancedWeather/issues/819) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `8414b3aa40731499f852c19f50dca98ae1ba9e5f` (`origin/master`).
Cost: **$0 spend**, offline/local synthetic inputs only, **0 provider requests**, **0 provider bytes**.

## Summary

M6.3.1 defines the private SQLite-backed provider coverage index, durable request/byte/cost ledger, pre-network transfer admission gate, and single-flight concurrency lock governing on-demand weather refreshes in Avalon (`avalon-provider-cache-policy/v1`). It provides one adapter-ready interface for WeatherNext 3 (`#834`), HRDPS (`#835`), and the live V4 observing plan adapter (`#837`), while preserving strict ADR 0001 decision-cutoff replay and ADR 0002 provenance/fidelity rules.

## Inputs and dated references

| Input | Kind | Dates / Window (UTC) | Role in M6.3.1 |
|---|---|---|---|
| St. John's & Whitbourne anchors (`avalon-stjohns`, `avalon-whitbourne`) | Synthetic named footprints (no raw private coordinates) | `2026-12-23T21:00:00Z` (`2026-12-23T17:30:00-03:30` NST) | Negative replay checks (late receipt at `21:05Z`, missing/expired/corrupt entries, pre-network rejections, no silent fallback) |
| Eligible upcoming event fixture (`jupiter` window) | Synthetic positive test fixture | `2027-01-10T01:30:00Z` to `2027-01-10T02:00:00Z` (`2027-01-09T22:00:00-03:30` NST) | Positive cache persistence across restarts, distinct `member-00`/`member-01` vs. `deterministic` identity, and `next_useful_check` horizon check (`412.5 h > 360 h` → next check `2026-12-26T01:30:00Z` / `2026-12-25T22:00:00-03:30` NST) |
| Distant event fixture | Synthetic timing fixture | `2027-02-01T00:00:00Z` | Verifies `next_useful_check` returns `beyond_horizon` (`2027-01-17T00:00:00Z` / `2027-01-16T20:30:00-03:30` NST) with zero invented weather values |
| Pinned M5 replay reference (`#739` / `#751`) | Baseline reference report | Init `2026-12-22T18:00:00Z`; receipt `2026-12-23T03:36:28.113539Z`; expires `2026-12-30T03:22:10Z` | Baseline comparison target for cache/replay behavior |

No raw provider payloads, private coordinates, API keys, or real state DB paths are committed to version control.

## Artifacts

- Core module (stdlib + existing `observing_plan` UTC/display helpers): [`provider_cache_policy.py`](../../../../../poc/map/server/avalon/provider_cache_policy.py)
- Read-only status route in [`routes.py`](../../../../../poc/map/server/avalon/routes.py):
  - `GET /avalon/provider-cache/policy` (loopback, same-origin, no query parameters, `Cache-Control: no-store`; exposes policy defaults and schema metadata only, never DB paths or payloads)
- Automated regression tests: [`test_provider_cache_policy.py`](../../../../../poc/map/server/avalon/test_provider_cache_policy.py)

## Coverage index schema and admission policy

### SQLite tables (private WAL database, dir `0o700`, file `0o600`)

1. **`coverage_index`** — Keyed by SHA-256 `key_id` over canonical sorted JSON of `CacheKey`. Stores:
   - `provider_id`, `product_id`, `spatial_footprint` (named region/bbox/cell ID only), `field`, `member_id` (preserves native ensemble member identity or `deterministic`), `revision`
   - `release_utc`, `received_utc` (actual complete receipt), `valid_start_utc`, `valid_end_utc`, `expires_utc`
   - `licence`, `attribution`, `store_allowed`, `share_allowed`, `units`, `evidence_kind` (`provider`, `retained`, `simulation`, `unknown`)
   - `pricing_model`, `currency`, `unit_rate_microusd`, `cost_microusd`, `byte_size`
   - `payload_sha256`, `metadata_json`, `metadata_sha256` (tamper-evident binding digest), `payload` (`BLOB`)
2. **`transfer_ledger`** — Durable admission accounting across restarts (`reserved`, `complete`, `failed`). Stores integer `reserved_bytes`/`actual_bytes` and exact integer micro-USD (`1e-6 USD`) `reserved_cost_microusd`/`actual_cost_microusd` to avoid floating-point drift. Failed reservations keep their full charge conservatively; `purge_expired()` evicts cached blobs without resetting ledger totals.
3. **`admission_audit`** — Append-only record of pre-network and revocation rejections using opaque `key_id` hashes (never consumes budget).
4. **`revoked_providers`** — Blocks revoked providers pre-network and purges cached payloads; mid-flight revocations discard the fetched payload before commit.
5. **`policy_state`** — Single-row durable state tracking schema version, latest configured ceilings, and `stopped` / `stop_reason` flag triggered by byte or cost overruns.

### Pre-network admission gate (`get_or_fetch`)

Before any network callback runs, the policy validates and rejects (with `fetch` call count `== 0`):

- **Privacy:** Rejects forbidden coordinate keys (`lat`, `lon`, `lng`, `latitude`, `longitude`, `coordinates`, `coord`, `coords`, `gps`) anywhere in metadata and raw coordinate pairs/labels in `spatial_footprint`.
- **Pricing:** Requires explicit `pricing_model` in `("free_public", "priced")`, currency `"USD"`, and finite non-negative rate/estimated cost. Rejects `"unpriced"`, unknown models, non-USD currencies, or contradictory non-zero `free_public` declarations.
- **Rights:** Requires `store_allowed=True`, `revoked=False`, and non-revoked provider status.
- **Expiry & ADR 0001 cutoff:** Rejects requests with `expires_utc <= now_utc` (`expired_request`) or `release_utc > decision_cutoff_utc` (`cutoff_incompatible`).
- **Ceilings:** Reserves against durable `BudgetCeilings` (default `$0.00` USD, 32 requests, 256 MiB; configurable authorized caps such as `$20.00` USD). Rejects `request_limit_exceeded`, `byte_limit_exceeded`, `cost_limit_exceeded`, or `ledger_stopped` prior to network access.

### Single-flight concurrency lock

- Maintains an in-process map of `key_id -> _InFlight` guarded by `threading.Lock`, with double-checked SQLite cache lookup before registering a leader.
- Identical concurrent callers for the same canonical key block on the leader's `threading.Event` and share **exactly one** fetch execution (`network_fetches=1` for leader, `0` with `shared_inflight=True` for waiting followers; subsequent reads hit SQLite with `network_fetches=0`).
- Distinct keys (including distinct `member_id` values or footprints) never collide and never collapse ensemble members.

### ADR 0001 & ADR 0002 enforcement

- If a fetch completes with `received_utc > decision_cutoff_utc`, the record is stored with its true `received_utc` (available to later cutoffs) while the earlier cutoff receives `status="unavailable"`, `reason="receipt_after_cutoff"`, and `payload=None`.
- Missing, expired, revoked, and integrity-corrupt records return explicit `unavailable` results with `silent_fallback_permitted=False` and `probability_claim_status="uncalibrated-withheld"`.
- `query_coverage(..., include_unavailable=True)` annotates excluded entries without exposing raw blobs.

## Comparison vs. pinned M5 cache/replay

Baseline references: [`docs/experiments/m5/v4/replay/README.md`](../../../m5/v4/replay/README.md) (`#739` / `#751`) and [`docs/experiments/m6/1/1/README.md`](../../1/1/README.md) (`#822`).

| Aspect | Pinned M5 cache/replay (`m4/cache`, `m4/budget`, `avalon/range_cache.py`) | M6.3.1 `provider_cache_policy.py` (`#828`) |
|---|---|---|
| Scope | Manual free-only M4 campaign acquisition (`CAMPAIGN_CACHE` + separate `m4-budget.sqlite`) and read-only Avalon replay (`range_cache.py`) | Unified private SQLite coverage index + budget ledger + single-flight gate for on-demand M6 refreshes |
| Pricing admission | Free-only booleans (`free=True`, `price_verified=True`); no priced USD cap integration in Avalon | Explicit `pricing_model` (`free_public`, `priced`, `unpriced`); exact micro-USD ledger with `$0` default and configurable caps (e.g., `$20`) |
| Pre-network expiry & cutoff | Expiry checked on cache read/acquire; cutoff checked in `range_cache` / `timeline_index` | Pre-network rejection of expired requests, `release_utc > decision_cutoff_utc`, unpriced transfers, revoked rights, and over-budget requests before callback invocation |
| Concurrency deduplication | SQLite `BEGIN IMMEDIATE` transaction serializes cross-process acquisitions | In-process single-flight `_InFlight` event deduplication + double-checked SQLite read + atomic `BEGIN IMMEDIATE` ledger reservation |
| Distant event behavior | Missing frame returns `why='No retained frame...'` | Explicit `unavailable` + `next_useful_check()` returning UTC and `America/St_Johns` horizon-entry time without invented conditions |
| Privacy & coordinate guards | `range_cache` strips `parentKeys` on read | Rejects forbidden coordinate keys and raw coordinate pairs in keys, footprints, and metadata before write or network access |
| M5 backwards compatibility | Existing M4/M5 modules and tests | Unchanged; all existing `test_range_cache`, `test_observing_plan`, `m4/cache`, `m4/budget`, and `m3/budget` tests pass |

## Verification results

All checks ran locally with zero network access and zero spend:

| Command / Suite | Result |
|---|---|
| `poc.map.server.avalon.test_provider_cache_policy` | **11 / 11 passed** |
| `poc.map.server.avalon.test_range_cache` | **12 / 12 passed** |
| `poc.map.server.avalon.test_observing_plan` | **11 / 11 passed** |
| Combined Avalon run (`test_provider_cache_policy` + `test_range_cache` + `test_observing_plan`) | **34 / 34 passed** (0.888 s) |
| Combined M3/M4 cache & budget run (`m4.cache.test_cache` + `m4.budget.test_budget` + `m3.budget.test_budget`) | **36 / 36 passed** (0.750 s) |

### Key acceptance test evidence

- **Single-flight concurrency:** 8 barrier-synchronized threads calling `get_or_fetch` on the same canonical key executed `fetch` **exactly 1 time** (1 leader with `network_fetches=1`, 7 followers with `network_fetches=0` and `from_cache=True`, including waiting threads with `shared_inflight=True`). A repeat read returned from SQLite with `network_fetches=0`.
- **Pre-network rejections (all `fetch_calls == 0`):** `expired_request`, `cutoff_incompatible`, `unpriced_transfer` (`"unpriced"` and unknown model), `invalid_pricing` (non-zero `free_public`, non-USD currency), `cost_limit_exceeded` (default `$0` cap and `$15 + $6 > $20` configured cap), `byte_limit_exceeded`, `request_limit_exceeded`, `rights_revoked`, `invalid_rights` (`store_allowed=False`).
- **Audit persistence fix verified:** Caught and fixed during implementation — rejections inside `_reserve_transfer` are now committed rather than rolled back when raising `TransferRejectedError` (verified `rejections_count == 10` across all 10 pre-network rejection cases).
- **WAL activation fix verified:** Caught and fixed during implementation — `PRAGMA journal_mode=WAL` is now executed on an autocommit connection before the initial `BEGIN IMMEDIATE` transaction (verified `PRAGMA journal_mode == "wal"` and file mode `0o600`).
- **ADR 0001 / ADR 0002 / privacy:** Late receipt (`21:05Z` vs `21:00Z` cutoff) excluded at `21:00Z` and visible at `21:10Z` (`17:35:00-03:30` NST); missing, expired, and tampered entries return `unavailable` with `silent_fallback_permitted=False`; byte overrun stops ledger and blocks subsequent transfers pre-network; mid-flight revocation discards payload; forbidden coordinate keys/pairs rejected pre-network; DB path absent from `ledger_summary()` and HTTP policy route.

## Limitations and evidence boundaries

- **Offline synthetic tests only:** No real provider network fetch, billing meter, or field verification was executed in M6.3.1. Adapters in `#834` and `#835` must enforce transport-level byte streaming limits, deadlines, redirect bans, and exact provider pricing verification.
- **In-process single-flight lock:** `_inflight` deduplicates concurrent threads within one Python process. Cross-process callers still serialize safely through SQLite `BEGIN IMMEDIATE` reservations, though cross-process in-flight event coalescing is not implemented here.
- **Read-only policy route exposes defaults only:** `GET /avalon/provider-cache/policy` does not open a live database file or expose real private ledger totals, keeping deployment DB paths isolated.
- **No probability claims:** Output metadata carries `probability_claim_status = "uncalibrated-withheld"` per [ADR 0002](../../../../decisions/0002-provider-fidelity.md).

## Handoff notes for downstream tasks

- **M6.3.2 (`#834`, WeatherNext 3 adapter):** Construct `CacheKey` with native `member_id` (e.g. `member-00`..`member-63`) and named `spatial_footprint` (`avalon-stjohns`, `avalon-whitbourne`, or canonical cell ID), pass explicit `PricingDeclaration`, and supply `FetchResult` with real `received_utc`, `release_utc`, and `expires_utc`.
- **M6.3.3 (`#835`, HRDPS adapter):** Construct `CacheKey` with `member_id="deterministic"`, explicit `units`, and ECCC licence metadata in `TransferRights`; rely on pre-network admission and WAL persistence to reuse repeated local queries at 0 fetches.
- **M6.5.1 (`#837`, Live V4 plan adapter):** Consume `get_or_fetch`, `query_coverage(..., decision_cutoff_utc=..., include_unavailable=True)`, and `next_useful_check()` for distant events, binding cached metadata to `avalon-observing-plan/v1` (`#822`) without exposing raw coordinates.

## Reproduction commands

Run from the repository root (or `/Users/tusharsariya/Projects/advancedWeather-828-m6`):

```sh
# 1. M6.3.1 provider cache policy + existing Avalon cache & observing plan tests
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest \
  poc.map.server.avalon.test_provider_cache_policy \
  poc.map.server.avalon.test_range_cache \
  poc.map.server.avalon.test_observing_plan -v

# 2. Existing M3/M4 budget & cache regression tests
PYTHONPATH=poc/map/server:. /Users/tusharsariya/Projects/advancedWeather-M4/poc/map/server/.venv/bin/python \
  -B -m unittest \
  poc.map.server.m4.cache.test_cache \
  poc.map.server.m4.budget.test_budget \
  poc.map.server.m3.budget.test_budget -v
```
