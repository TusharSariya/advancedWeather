# M6.5 · Combined integration verification (Epic #821)

December 23, 2026 · [Epic #821](https://github.com/TusharSariya/advancedWeather/issues/821) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Base commit: `f1048d1a9142fcac7229e2bf407af621cbbf8d63` (branch `issue/821-m6`, containing all five merged M6.5 child tasks).
Cost: **$0 spend**, offline/local execution only, **0 external network requests**, **0 provider bytes downloaded**.

## Summary

All five merged M6.5 modules chain end-to-end inside the existing Avalon app over real loopback-guarded HTTP endpoints (`POST /avalon/v4/live-request` → `POST /avalon/v4/live-scenarios` → `POST /avalon/v4/event-success` → `POST /avalon/v4/live-decision` → `POST /avalon/v4/recompute`), all enforcing `Origin` checks (HTTP 403), duplicate JSON key rejection (HTTP 400), `Cache-Control: no-store`, `silent_fallback_permitted: false`, `demo_fallback_used: false`, and `probability_claim_status: "uncalibrated-withheld"`.

During integration testing, chaining the real **64-member** native ensemble output of `#837` → `#842` → `#844` directly into `#845` exposed a genuine missing guard in [`v4_live_decision.py`](../../../../poc/map/server/avalon/v4_live_decision.py): unlike pinned M5 [`v4_decision.py`](../../../../poc/map/server/avalon/v4_decision.py), `v4_live_decision.py` did not enforce `MAX_COMPLETIONS = 1024` before calling `evaluate_exact()` → `JointWorlds.completions()`, causing an indefinite hang on `2^64` (unsupported telescope optics) and `2^28` (partial-cloud + dropped-frame visual mode) completions. Adding the matching `MAX_COMPLETIONS` short-circuit guard in `v4_live_decision.py` restores bounded abstention (`action: "abstain"`, `completion_budget_exceeded`, exact preserved `missing_mass`, zero dropped unknowns or renormalization) and cuts the full 6-test integration suite to **1.39 s**.

Provider, retained, and simulated evidence stay strictly separated per [ADR 0001](../../../decisions/0001-forecast-availability.md) and [ADR 0002](../../../decisions/0002-provider-fidelity.md). Repeating the full pipeline with expired sources suppresses every recommendation across all five routes (`expired`, `0` eligible frames, `abstain`, `recommended_site_id: null`, `winner_site_id: null`, parked stop `return`) — **no stale recommendation survives**.

## Integrated modules (all merged on `origin/master`)

| Child | Issue | Module / Endpoint | Role in pipeline | Report |
|---|---|---|---|---|
| M6.5.1 | [#837](https://github.com/TusharSariya/advancedWeather/issues/837) | [`v4_live_adapter.py`](../../../../poc/map/server/avalon/v4_live_adapter.py) · `POST /avalon/v4/live-request` | Live plan adapter replacing fixed `#739` replay defaults with explicit release/receipt/expiry gates | [`m6/5/1/README.md`](1/README.md) |
| M6.5.2 | [#842](https://github.com/TusharSariya/advancedWeather/issues/842) | [`v4_live_scenarios.py`](../../../../poc/map/server/avalon/v4_live_scenarios.py) · `POST /avalon/v4/live-scenarios` | Matched 64-member directional weather scenarios, zero renormalization, parity vs `#751` | [`m6/5/2/README.md`](2/README.md) |
| M6.5.3 | [#844](https://github.com/TusharSariya/advancedWeather/issues/844) | [`v4_event_success.py`](../../../../poc/map/server/avalon/v4_event_success.py) · `POST /avalon/v4/event-success` | Per-world event-specific observing outcomes across recording, fixed exposure, visual, and telescope modes | [`m6/5/3/README.md`](3/README.md) |
| M6.5.4 | [#845](https://github.com/TusharSariya/advancedWeather/issues/845) | [`v4_live_decision.py`](../../../../poc/map/server/avalon/v4_live_decision.py) · `POST /avalon/v4/live-decision` | Live V4 stay/wait/drive exact margin engine, switch hurdle, abstention, Hoeffding sampling control | [`m6/5/4/README.md`](4/README.md) |
| M6.5.5 | [#846](https://github.com/TusharSariya/advancedWeather/issues/846) | [`v4_live_recompute.py`](../../../../poc/map/server/avalon/v4_live_recompute.py) · `POST /avalon/v4/recompute` | Immutable `D0 → D1` departure and parked-stop recomputation with strict cutoff/hash chaining | [`m6/5/5/README.md`](5/README.md) |

Combined integration test suite: [`poc/map/server/avalon/test_m6_epic5_integration.py`](../../../../poc/map/server/avalon/test_m6_epic5_integration.py).

## Inputs and evidence separation

| Input | `evidence_kind` / mode | Source / Provenance | Timestamps (UTC / `America/St_Johns`) |
|---|---|---|---|
| Synthetic 64-member WN3 cloud trajectories (`st-johns`, `whitbourne`) + `EventIndex` + `ProviderCachePolicy` | `provider` (`live_plan`, synthetic test fixtures in memory) | 36 clear (`0..35`), 20 partial-cloud (`36..55`), 8 dropped (`56..63`); 45° terrain ridge at `whitbourne` (`170°–190°`) blocking Jupiter (`180°`, alt `35°`) | Run `2026-12-23T18:00:00Z`, receipt `19:00:00Z`, cutoff `21:00:00Z` (`17:30 NST`), window `22:00Z–23:00Z` (`18:30–19:30 NST`), valid expiry `2026-12-30T00:00:00Z` |
| Expired-source replay | `provider` (`live_plan`, expired prior to cutoff) | Same 5-route pipeline with `expires_utc: 2026-12-23T20:00:00Z` | Received `18:45:00Z`, expired `20:00:00Z` < cutoff `21:00:00Z` (`17:30 NST`) |
| Late weather update (`whb-update-2105`) | `provider` (`live_plan`) | Synthetic update for `D0 → D1` recompute chain | Issued `21:02Z`, published `21:03Z`, received `21:05Z` (excluded at `21:00Z`, admitted at `21:10Z`) |
| Hurdle-gated synthetic drive & revocations | `simulation` | Synthetic `avalon-osrm-graph/v1` (`st-johns` ↔ `whitbourne`, `1800 s` each way) + paired outcomes | Cutoff `2027-01-11T00:00:00Z`, window `01:00Z–02:00Z`, deadline `03:00Z` |
| Distant eclipse abstention | `provider` (`live_plan`) | `schedule_request` for `synthetic-distant-eclipse-2027` | Cutoff `2026-12-23T21:00:00Z`, window `2027-06-01T14:00Z–17:00Z` (next check displayed in `NDT -02:30`) |
| Pinned M5 `#751` baseline | `retained` (read-only local SQLite) + live `POST /avalon/trip-v4` | `~/.local/state/advancedWeather/m5-wn3.sqlite` (when present, opened `mode=ro&immutable=1`) & [`v4_replay.py`](../../../../poc/map/server/avalon/v4_replay.py) | Checked via `v4_replay --require-retained` |

No API keys, raw provider payloads (`RAW-PRIVATE-PROVIDER-BYTES-DO-NOT-EMIT` sentinel checked absent from every response), private coordinates, or personal routes are committed or emitted.

## End-to-end integrated trace

From `poc.map.server.avalon.test_m6_epic5_integration`:

```json
{
  "m6_epic5_pipeline": "PASS",
  "step1_status": "ready",
  "step2_paired_complete": 56,
  "step2_paired_missing": 8,
  "step3_telescope_status": "unknown",
  "step4_action": "abstain",
  "step5_d1_elapsed_s": 600.0,
  "expired_step1_status": "expired",
  "expired_step2_eligible": 0,
  "expired_step4_status": "expired",
  "expired_step4_action": "abstain",
  "expired_step5_action": "return"
}
```

From `v4_replay --require-retained` (local immutable M5 archive, 0 external network attempts):

```json
{
  "apiRequests": 10,
  "blockedNetworkAttempts": 0,
  "coldMs": 367.12,
  "immutableStores": 1,
  "opening": {
    "conditionalMargin": [0.12, 0.52],
    "samplingAllowance": 0.13239375566353537,
    "tieWeight": 0.54,
    "unknownMargin": [-1.08, 0.92]
  },
  "peakRssBytes": 99254272,
  "providerBytes": 0,
  "providerRequests": 0,
  "requestBodyBytes": 4947,
  "responseBodyBytes": 100582,
  "retained": {
    "earlyPresent": 0,
    "eligibleByTown": {"st-johns": 116, "whitbourne": 106},
    "eventMissingMass": 1,
    "missingPresent": 0,
    "nativeValues": 1024,
    "pairedMembers": 36
  },
  "stopActions": {
    "absent": "return",
    "late": "return",
    "received": "continue",
    "uninformative": "return"
  },
  "warmMs": [269.37, 271.61, 276.65]
}
```

## Integration checks verified

| Epic / ADR check | Result |
|---|---|
| Full 5-route loopback HTTP chain (`live-request` → `live-scenarios` → `event-success` → `live-decision` → `recompute`) with `Origin` 403, duplicate-key 400, `Cache-Control: no-store`, zero forbidden coordinate/probability keys, zero sentinel byte leaks | **PASS** |
| Evidence separation: simulation WN3 weather blocked on provider live plan (`simulation_disallowed_for_non_simulation_plan`) | **PASS** |
| `#751` opening reversal & `POST /avalon/trip-v4` parity: unknown timing weights `[0, 1]` → `[-27/25, 23/25]`, tie weight `0.54`, abstain; stipulated `[0.60, 0.80]` → `[0.12, 0.52]`, switch-hurdle abstain; Hoeffding `sampling_allowance` matches M5 `samplingAllowance` and `error_bounds()["allowance"]` to `1e-12` | **PASS** |
| `#751` parked-stop parity across all 5 qualifiers: `informative` → `continue` (`1/1` h); `late`/`absent`/`uninformative`/`expired` → `return` (`2/5` h) | **PASS** |
| Hurdle-gated synthetic drive wins (`whitbourne`, exact margin `23/25`) and is immediately revoked by each tightening: return deadline, outbound drive cap, closed access, unknown access (stays `unresolved`), raised switch hurdle (`0.95`), obstructed viewing direction, and dropped worlds | **PASS** |
| Short-opening recording vs fixed exposure: `90 s` aligned opening passes `60 s` recording and fails `180 s` fixed exposure; shifted `120 s` opening passes `90 s` recording and fails `60 s` scheduled exposure (`scheduled_exposure_missed_opening`) | **PASS** |
| Unsupported telescope optics (`seeing_supported=False`): produces explicit `status: "unknown"` (`quality: null`, `mass: 1/1`) at `st-johns` without collapsing `visual` (`9/16` pass, `7/16` unknown) or `continuous_recording`, while `whitbourne` terrain ridge produces `fail` (`1/1`) | **PASS** |
| Dropped-frame anti-inflation: dropping 10 hard cloudy members from a 40-clear / 24-cloudy 64-member ensemble keeps lower bound at `40/64` (`5/8`), reports `missing_mass: 10/64` (`5/32`), sets `renormalization_applied: false` (never inflated to `40/54`), and paired difference lower bound `<= 0` | **PASS** |
| 64-member unknown-completion budget guard (`MAX_COMPLETIONS = 1024`): both `telescope` (`missing_mass: 1.0`, `2^64` completions) and partial-coverage `visual` (`missing_mass: 7/16 = 0.4375`, `2^28` completions) return `action: "abstain"`, `completion_budget_exceeded`, `winner_site_id: null` in milliseconds with zero renormalization | **PASS** |
| Immutable `D0 → D1` recompute chain: late update (`21:05Z`) excluded at `21:00Z` (`action: "recheck"`), admitted at `21:10Z` (`revision_index: 1`, `parent_decision_id`, `prior_decision_sha256`, `elapsed_seconds: 600.0`, `NST`), `D0` unchanged byte-for-byte, `verify_decision_chain` passes; tampered `D0` (`prior_decision_tampered`) and unparked driving check (`unparked_en_route_recheck_forbidden`) rejected HTTP 400 | **PASS** |
| Distant eclipse zero-download abstention: `weather_schedule_state: "distant"`, `download_permitted: false`, `network_fetches: 0`, `invented_weather: false`, `NDT (-02:30)` next-check display, `action: "abstain"`, `winner_site_id: null` | **PASS** |
| Expired-source full 5-route replay: `e1` `expired`, `e2` `0` eligible frames & `paired_missing_mass: 1/1`, `e3` zero `pass` outcomes, `e4` (with `weather_schedule`) `expired`/`abstain`/`null` winner, `e4_no_sched` (without `weather_schedule`) `unavailable`/`abstain`/`event_visibility_expired`/`null` winner, `e5` `return` with `expired` exclusion — **no stale recommendation survives** | **PASS** |
| Retained local M5 `m5-wn3.sqlite` parity: `eligible_by_site: {"st-johns": 116, "whitbourne": 106}`, `paired_complete_members: 36`, `paired_missing_members: 28`, `exact_parity: true` | **PASS** |

## Comparison vs. pinned M5 replay (`#751` / `POST /avalon/trip-v4`)

| Aspect | Pinned M5 (`POST /avalon/trip-v4` / `v4_replay.py`) | M6.5 integrated pipeline | Effect |
|---|---|---|---|
| Input source | Fixed `#739` / `#751` replay bundle | Live plan adapter (`avalon-v4-live-request/v1`) with explicit release/receipt/expiry | Removes hardcoded replay defaults while preserving explicit replay |
| Matched scenarios & missingness | 36 paired / 28 missing members (`116` / `106` eligible frames) | Exact parity on retained `m5-wn3.sqlite` + arbitrary 64-member live ensembles with `renormalization_applied: false` | Prevents dropped frames or partial cloud from inflating clear odds |
| Completion budget guard | `MAX_COMPLETIONS = 1024` in `v4_decision.py` | Added matching `MAX_COMPLETIONS = 1024` short-circuit guard in `v4_live_decision.py` | Eliminates `2^N` hang on native 64-member `event_success` outputs |
| Opening & parked-stop math | `unknownMargin: [-1.08, 0.92]`, `conditionalMargin: [0.12, 0.52]`, `tieWeight: 0.54`, `samplingAllowance: 0.132393755664` | Identical exact `Fraction` values (`-27/25`, `23/25`, `3/25`, `13/25`) and identical `continue`/`return` actions | Full mathematical parity with final `#682` V4 design |
| Expired source behavior | Static archive only | Every stage gates on `expires_utc` and abstains / returns; zero stale recommendation survives | Enforces [ADR 0001](../../../decisions/0001-forecast-availability.md) & [ADR 0002](../../../decisions/0002-provider-fidelity.md) end-to-end |

## Bug found and fixed during integration

- **Missing `MAX_COMPLETIONS` guard in `poc/map/server/avalon/v4_live_decision.py` (fixed minimally in this branch):**
  - **Symptom:** Calling `POST /avalon/v4/live-decision` with the real 64-member output of `POST /avalon/v4/event-success` hung indefinitely in `fractions._sub` inside `v4_worlds.JointWorlds.completions()`.
  - **Root cause:** `v4_event_success.py` emits a distinct `unknown_token` per `(member_label, site_id, mode)` (`f"unk:{w['member_label']}:{site_id}:{mode}"`). Child unit tests used 1-member fixtures (`<= 4` completions). On a real 64-member ensemble (`telescope` with unsupported optics → `64` unknown tokens at `st-johns`, or partial-coverage `visual` → `28` unknown tokens at `st-johns`), `v4_live_decision.py` lacked the `MAX_COMPLETIONS = 1024` check already present in pinned M5 `v4_decision.py` lines 23 and 401.
  - **Minimal fix:** Imported `MAX_COMPLETIONS` from `.v4_decision`, added short-circuiting `_completion_count(worlds, limit=MAX_COMPLETIONS)`, added optional `missing_mass` parameter to `_empty_envelope()`, and abstained safely with `reasons: ["completion_budget_exceeded", ...]` and preserved `missing_mass` whenever `cases` exceeds the budget (or appends `completion-budget/{model_id}` to `unresolved_reason_tokens` if only a subset of models exceeds it).

## Verification results

All suites ran locally offline at **$0 spend** on branch `issue/821-m6`:

| Command / Suite | Result |
|---|---|
| `poc.map.server.avalon.test_m6_epic5_integration` | **6 / 6 passed** (1.389 s) |
| `poc.map.server.avalon.test_v4_live_adapter` | **8 / 8 passed** |
| `poc.map.server.avalon.test_v4_live_scenarios` | **8 / 8 passed** |
| `poc.map.server.avalon.test_v4_event_success` | **15 / 15 passed** |
| `poc.map.server.avalon.test_v4_live_decision` | **14 / 14 passed** |
| `poc.map.server.avalon.test_v4_live_recompute` | **13 / 13 passed** |
| Combined 6-suite run (`unittest`) | **64 / 64 passed** (4.946 s) |
| `python -B -m poc.map.server.avalon.v4_replay --require-retained` | **exit 0** (`blockedNetworkAttempts: 0`, `providerBytes: 0`) |

*(Note: pre-existing `ResourceWarning: unclosed database` notices appeared from `poc/map/server/m4/sky/capture.py` during `test_v4_live_adapter`; zero errors or failures occurred.)*

## Unresolved risks, limitations, and decisions (ADR 0002)

1. **Per-member token granularity when optics are uniformly unsupported:** `v4_event_success.py` line 1564 assigns a separate `unknown_token` per `(member_label, site_id, mode)` even when the cause is a shared site-wide optics limitation (`seeing_supported=False`). With the `MAX_COMPLETIONS` guard in place, `v4_live_decision.py` now abstains cleanly instead of hanging; a follow-up optimization could share a single site-level `Unknown` token for uniform optics failure while still keeping the `MAX_COMPLETIONS` guard for independent dropped weather frames.
2. **Exact-completion budget vs. analytical interval bounds:** When `> 10` independent `(member, site)` cells are unknown (`> 1024` completions), `v4_live_decision.py` abstains conservatively via `completion_budget_exceeded` rather than computing analytical bounds on `delta_q`. That guarantees zero false wins and zero hangs, at the cost of abstaining even if one site dominates strongly under a known worst-case completion.
3. **No uncalibrated probability claims & optional field calibration:** `probability_claim_status` is fixed to `"uncalibrated-withheld"` across every M6.5 module. Field calibration against real observing outcomes remains optional and unperformed.
4. **Local archive dependency:** `test_retained_m5_wn3_sqlite_parity_if_present` skips gracefully if `~/.local/state/advancedWeather/m5-wn3.sqlite` is absent or expired; in this environment the archive was present and passed exact `#751` parity.
5. **Pre-existing `ResourceWarning` in `m4/sky/capture.py`:** Outside M6.5 scope; left untouched.
6. **Related decisions & specs:** [PRD 0001](../../../prd/0001-observing-trip.md), [RFC 0001](../../../rfc/0001-replay.md), [ADR 0001](../../../decisions/0001-forecast-availability.md), [ADR 0002](../../../decisions/0002-provider-fidelity.md).

## Reproduction commands

Run from the repository root:

```sh
# 1. Combined M6.5 integration suite + all 5 child suites (64 tests, offline, $0 spend)
uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest \
  poc.map.server.avalon.test_m6_epic5_integration \
  poc.map.server.avalon.test_v4_live_adapter \
  poc.map.server.avalon.test_v4_live_scenarios \
  poc.map.server.avalon.test_v4_event_success \
  poc.map.server.avalon.test_v4_live_decision \
  poc.map.server.avalon.test_v4_live_recompute -v

# 2. Pinned M5 #751 replay baseline (read-only local SQLite, 0 network requests)
uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.avalon.v4_replay --require-retained
```
