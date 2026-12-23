# M6.5.1 · Live observing-plan adapter for V4

December 23, 2026 · [Issue #837](https://github.com/TusharSariya/advancedWeather/issues/837) · [Parent #821](https://github.com/TusharSariya/advancedWeather/issues/821) · [Final V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Implemented the versioned live plan adapter [`v4_live_adapter.py`](../../../../../poc/map/server/avalon/v4_live_adapter.py) and loopback-guarded HTTP route `POST /avalon/v4/live-request` in [`routes.py`](../../../../../poc/map/server/avalon/routes.py). The adapter binds a validated [`avalon-observing-plan/v1`](../../../../../poc/map/server/avalon/observing_plan.py) plan (#822), [`EventIndex`](../../../../../poc/map/server/avalon/event_index.py) event editions (#827), and [`ProviderCachePolicy`](../../../../../poc/map/server/avalon/provider_cache_policy.py) weather revisions (#828) into a deterministic, traceable `avalon-v4-live-request/v1` envelope for M6.5.2 (#842).

The existing `#739` pinned replay endpoint (`POST /avalon/trip-v4`) remains unchanged and explicitly selectable only via `plan_kind: "pinned-replay"` with `replay_ref.explicit_selection: true` and `replay_ref.issue: 739`. All verification ran offline with synthetic/local fixtures, zero provider requests, zero provider bytes, and `$0` spend.

## Contract: `avalon-v4-live-request/v1`

| Field | Purpose |
|---|---|
| `schema_version` | Fixed `"avalon-v4-live-request/v1"`, separate from `/avalon/trip-v4` replay (`version: 1`). |
| `request_id` / `trace_id` | Deterministic SHA-256 IDs derived from `(schema_version, mode, plan_revision, decision_cutoff_utc, event_edition, weather_revisions, replay_ref)` (plus interval, sites, `as_of_utc`, and `v4_settings_sha256` for `trace_id`). |
| `mode` | Strictly `"live_plan"` or `"pinned_replay"`. |
| `status` / `v4_inputs_ready` | `"ready"`, `"unavailable"`, `"stale"`, or `"expired"`; `v4_inputs_ready` is `true` only when `status == "ready"`. |
| `display_timezone` | Fixed `"America/St_Johns"`; all joins occur in UTC RFC 3339 with derived local display mirrors. |
| `plan` | Normalized plan revision, redacted `origin_ref`, `candidate_site_ids`, `observing_mode`, `interval`, `decision_cutoff` (UTC + local), and `constraints`. |
| `replay_selected` / `replay_target` | `false` / `null` in `live_plan` mode; explicit `#739` `/avalon/trip-v4` target metadata only in `pinned_replay` mode. |
| `event` | Resolved `EventIndex` edition provenance, per-site horizon/visibility summaries, `superseded_editions`, `excluded_editions`, and `late_excluded_count`. |
| `weather` | Metadata-only eligible and excluded `ProviderCachePolicy` revisions (hashes and rights, never raw bytes), `member_ids`, `paired_member_ids`, and per-site coverage. |
| `sites` | Registered public-site status and redacted coordinate markers (`private_coordinates_redacted: true`, no lat/lon keys). |
| `v4_settings` / `v4_settings_sha256` | M5 V4 observer settings projected via `to_v4_settings(plan)`. |
| `gaps` | Structured `{stage, code, message}` list explaining every missing, stale, expired, late, revoked, or mismatched input. |
| `evidence_separation` | Flags distinguishing `provider`, `retained`, `simulation`, and `unknown` evidence kinds across event and weather inputs. |
| `silent_fallback_permitted` / `demo_fallback_used` | Always `false` / `false`. |
| `probability_claim_status` | Propagated from plan (`"uncalibrated-withheld"`, `"provider-attributed-only"`, or `"none"`); uncalibrated probability fields are rejected. |
| `handoff_target` | `"M6.5.2/#842"`. |

## Comparison vs. pinned M5 `#739` replay

| Dimension | M5 `#739` replay ([baseline](../../../m5/v4/replay/README.md)) | M6.5.1 live adapter (`#837`) |
|---|---|---|
| Endpoint | `POST /avalon/trip-v4` (unchanged) | `POST /avalon/v4/live-request` (additive) |
| Input contract | Observer settings only (`version: 1`); fixed opening/adaptive fixtures and pinned two-town WN3 slice | `avalon-observing-plan/v1` + `EventIndex` + `ProviderCachePolicy` revisions + optional `weather_selectors` |
| Trace identity | None (single pinned demo context) | Deterministic `request_id` and `trace_id` bound to plan revision, event edition, weather revisions, cutoff, and settings |
| Two distinct plans | Same two-town opening/replay context | Strictly distinct `trace_id`, `request_id`, and resolved event/weather inputs |
| Missing/stale/late inputs | Fixed demo remains in `opening`/`adaptive`; only `retained` flips unavailable | Returns `status: "unavailable" \| "stale" \| "expired"` and `v4_inputs_ready: false` with explicit `gaps`; never loads `#739` demo |
| Replay selection | Always selected | Opt-in only via `plan_kind: "pinned-replay"` + `replay_ref.explicit_selection: true` + `replay_ref.issue: 739` |
| Member identity & evidence mixing | Fixed WN3 64-member slice | Preserves `member_id` across candidate sites; rejects unpaired coverage and blocks `simulation` weather for `provider`/`retained` plans |

Note on enum alignment: `observing_plan.py` defines the canonical replay `plan_kind` value as `"pinned-replay"` (hyphenated) with required `replay_ref.explicit_selection: true`. This adapter preserves that contract verbatim and rejects non-canonical strings such as `"replay"`.

## Inputs and test results

Negative-case anchor from Issue #837: `st-johns` and `whitbourne` at decision cutoff `2026-12-23T21:00:00Z` (`2026-12-23T17:30:00-03:30` `America/St_Johns`). All test inputs in [`test_v4_live_adapter.py`](../../../../../poc/map/server/avalon/test_v4_live_adapter.py) are synthetic, offline, and stored in isolated temporary directories.

| Check | Outcome |
|---|---|
| Two distinct live plans (Jupiter Dec 23–24 vs. Comet Dec 26) and changed `v4_settings` | Distinct `trace_id`, `request_id`, `plan.revision`, event editions, weather revisions, and `v4_settings_sha256`; deterministic on repeat; zero raw payload bytes or coordinate keys in JSON output. |
| Missing `EventIndex` / `ProviderCachePolicy` or empty stores at `2026-12-23T21:00:00Z` | `status: "unavailable"`, `v4_inputs_ready: false`, `replay_selected: false`, `replay_target: null`, `demo_fallback_used: false`, explicit gap codes (`event_index_unavailable`, `weather_cache_unavailable`, `event_coverage_missing`, `weather_revision_missing`). |
| Late-received weather (`21:15Z > 21:00Z` cutoff) | Excluded with `reason: "receipt_after_cutoff"`, zero eligible revisions; advancing cutoff to `21:30Z` admits the same stored records without changing the earlier cutoff result. |
| Expired, mid-window-expiring, revoked, and simulation weather | Marked `expired` (`snapshot_expired`) or `unavailable` (`weather_expires_before_interval_end`, revocation, `simulation_disallowed_for_non_simulation_plan`); never substituted. |
| Late event edition and `evidence_kind: "unknown"` | Excluded with `receipt_after_cutoff` (`late_excluded_count: 1`) or `event_evidence_unknown`; no silent fallback. |
| Partial site coverage and unpaired members | `weather_site_coverage_missing` when only `st-johns` exists; `no_paired_member_coverage` when `member-00` covers `st-johns` and `member-99` covers `whitbourne`. |
| Explicit `#739` replay vs. implicit/invalid replay | `plan_kind: "pinned-replay"` with `explicit_selection: true` and `issue: 739` returns `mode: "pinned_replay"` and `replay_target.endpoint: "/avalon/trip-v4"`; expired pin returns `status: "expired"`; missing `replay_ref`, `explicit_selection: false`, `issue: 999`, `"live"` + `replay_ref`, or `"replay"` are rejected. |
| Privacy, schema, and claim guards | Raw coordinate keys, bare coordinate pairs, unknown `schema_version`, `silent_fallback_permitted: true`, and uncalibrated probability fields (`probability_claim`, `success_probability`, `trip_success_probability`) are rejected with `LiveAdapterError` / HTTP 400. |
| HTTP route coexistence & security | `POST /avalon/v4/live-request` returns `Cache-Control: no-store`, 200 on valid/gap envelopes, 400 on duplicate keys/private coords/probability claims/bad content-type/query params, 403 on cross-origin, 413 over 32,768 bytes. Existing `POST /avalon/trip-v4` stays intact and returns 200. |

Automated command results (run on `issue/837-m6`):

- `test_v4*.py` discovery (including new `test_v4_live_adapter.py`): **93 tests, OK (2 opt-in cache checks skipped)**.
- `test_v4_live_adapter.py`, `test_observing_plan.py`, `test_event_index.py`, `test_provider_cache_policy.py`: **41 tests, OK**.

## Limitations and handoff to M6.5.2 (#842)

- This task builds and tests the **request adapter contract** only. Executing the V4 decision engine on live provider cloud/horizon inputs and verifying real selected-event outputs belongs to M6.5.2 (#842).
- Default `create_app()` does not attach a live `ProviderCachePolicy` database path to `app.state.provider_cache_policy` (by design, to avoid silent state or fixture loading). Callers and M6.5.2 must explicitly mount a private local `ProviderCachePolicy` instance or pass it to `build_live_v4_request`.
- Synthetic fixtures establish contract, cutoff isolation ([ADR 0001](../../../../decisions/0001-forecast-availability.md)), and provenance/anti-fallback behavior ([ADR 0002](../../../../decisions/0002-provider-fidelity.md)), not live weather skill or observing-success calibration.
- Weather coverage matching uses explicit `spatial_footprint == site_id` or `metadata.site_ids`; grid-cell-to-site mapping for live WeatherNext 3 (#834) and HRDPS (#835) adapters will populate those descriptors when wired in.
- No browser UI change is included in #837; route tests cover HTTP contract parity and security guards.

## Reproduce locally

Run from the repository root (`$0` spend, offline):

```sh
export PYTHONPATH=poc/map/server:.

offline() {
  uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
    --with numcodecs --with blosc2 --with eccodes --with google-crc32c "$@"
}

offline python -B -m unittest discover -s poc/map/server/avalon -t . -p 'test_v4*.py' -v
offline python -B -m unittest \
  poc/map/server/avalon/test_v4_live_adapter.py \
  poc/map/server/avalon/test_observing_plan.py \
  poc/map/server/avalon/test_event_index.py \
  poc/map/server/avalon/test_provider_cache_policy.py -v
git diff --check 26c029db71c65e06d222a237627427ad6b0b73b1..HEAD
```
