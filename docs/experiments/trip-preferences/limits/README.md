# Timed trip limits and observing requirements

Offline experiment for [issue #729](https://github.com/TusharSariya/advancedWeather/issues/729), checked 2026-12-23. The [trace](trace.json) uses wholly synthetic travel, access and observing conditions. It adapts the event rules from [#19](../../19-event-windows/README.md) and the timed plan semantics from [#33](../../33-trip-options/README.md). The retained upstream reports provide contract evidence. Their historical geometry and route outputs are separate from the simulated results below.

## Evaluator

The [module](../../../../poc/map/server/avalon/trip_limits.mjs) exports `evaluateTripLimits({plans, scenarios, limits})`, which returns one reason-table row per plan and scenario in input order.

- A plan has an `id` and a `kind` of `home` or `away`. Supply exactly one home plan. The home plan has no driving or return checks and still receives access and observation checks.
- A scenario has an `id`, an unchanged finite nonnegative `weight` and a `byPlan` object keyed by plan ID. Each visit may supply `access`, `outboundDriveSeconds`, `returnUtc`, `readyUtc`, `observingEndUtc` and `intervals`. Readiness includes setup and cooldown. The scheduled observing end reserves packing and the complete return itinerary. Route timing and access are already evaluated upstream for each scenario. An absent visit or absent evidence field retains unknown evidence.
- `limits` defines the common event through `eventStartUtc` and `eventEndUtc`, a hard `maxOutboundDriveSeconds`, a `returnDeadlineUtc`, a positive `minimumContinuousSeconds` and optional required `contacts`. Each named contact is a half-open window with `startUtc` and `endUtc`, or a single instant with `atUtc`. Equality with the drive cap and return deadline is allowed.
- Observation intervals use `startUtc`, `endUtc` and `status` of `pass`, `fail` or `unknown`. Supply ordered, disjoint intervals certifying the stated condition throughout each half-open span, including its start. Use dated UTC timestamps ending in `Z`, with optional fractional seconds up to millisecond precision. Unknown or omitted spans contribute only to possible coverage. Known obstructions split both bounds. Contact coverage is checked separately for every named contact. A contact at the end of a usable span requires evidence from the following span.

Eligibility is `eligible`, `excluded` or `unresolved`. A known access closure, excessive outbound drive or missed return deadline excludes the visit. Missing or stale logistics evidence leaves eligibility unresolved unless another check excludes it. Individual reasons remain in the row. Observation is `pass`, `fail` or `unknown`, with binary `qualityBounds` of `[1,1]`, `[0,0]` or `[0,1]`. The longest guaranteed run must meet the continuous threshold and every required contact must be guaranteed for a pass. If the possible coverage cannot meet either requirement, the observation fails. Missing readiness or observing end permits an upper bound using any known boundary and withholds positive guaranteed coverage.

For M5.7.4, use eligibility and observation bounds as separate inputs and keep all rows for each plan, including home and zero-weight rows. The bounds describe observing quality conditional on that visit schedule. For M5.7.5, each row carries reason codes, status, affected contact ID where applicable, and continuity bounds in seconds.

## Simulated acceptance results

The table shows the independently specified expectations and the observed away-plan output. Every scenario also retained an eligible home plan with a known failed observation. The 12 rows retained their original scenario IDs and weights.

| Fixture | Expected and observed eligibility | Expected and observed observation | Guaranteed to possible longest run | Contact result | Reasons |
|---|---|---|---:|---|---|
| Ten clear minutes at both travel limits | Eligible | Pass | 600–600 s | Pass | — |
| Two six-minute runs with a known obstruction | Eligible | Fail | 360–360 s | Fail | `CONTINUOUS_TIME_INSUFFICIENT`, `CONTACT_MISSED` |
| Return one minute late | Excluded | Pass | 600–600 s | Pass | `RETURN_DEADLINE_MISSED` |
| Two six-minute runs with an unobserved interruption | Eligible | Unknown | 360–840 s | Unknown | `CONTINUITY_UNRESOLVED`, `CONTACT_UNRESOLVED` |
| Missing access | Unresolved | Pass | 600–600 s | Pass | `ACCESS_UNKNOWN` |
| Eleven clear minutes with a separate obstructed contact | Eligible | Fail | 660–660 s | Fail | `CONTACT_MISSED` |

Run from the repository root.

```sh
node --test poc/map/server/avalon/test_trip_limits.mjs
python3 -B docs/experiments/19-event-windows/proof.py
python3 -B docs/experiments/33-trip-options/proof.py
python3 -B docs/experiments/33-trip-options/integration.py
git diff --check
```

All 14 focused tests and the three upstream proofs passed. Focused tests also cover clipping, adjacent spans, an exact contact at an interval boundary, known closure, incomplete timing, coupled reason reporting and invalid inputs.

Live inputs and integration remain open. No verified access, route timing, local contact timing, observing cadence, weather interruptions or field observations enter this evaluator. Upstream code must establish what the plan could know at its decision cutoff and certify coverage between observations. The possible bounds allow all unknown spans to pass and can be loose when additional physical constraints couple them. The experiment establishes no forecast skill or calibrated trip probabilities. It used no downloads, network calls or cloud spend.
