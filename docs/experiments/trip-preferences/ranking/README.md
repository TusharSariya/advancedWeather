# Reranking cached observing trips

2026-12-23. [Issue #731](https://github.com/TusharSariya/advancedWeather/issues/731) uses an offline [fixture](fixture.json) with invented travel, access and observing conditions. The [limit evaluator](../limits/README.md) and [ordinary-session score](../quality/README.md) provide reused contracts and upstream evidence. All results below are simulated.

## Replay contract

[`rankCachedTrips`](../../../../poc/map/server/avalon/trip_ranking.mjs) accepts `{plans, scenarios, limits, decisionUtc, preferences}`. Supply the whole cache on each call, including previously excluded and dominated candidates. The cache uses #729 plan IDs, scenario IDs and weights, and per-plan logistics and binary event intervals. Include exactly one home plan. The call recomputes every plan and returns the edited parameters, scenario rows, component bounds, paired margins, rank bounds and candidate IDs.

- Edit `strictness`, `goalMinutes` and `delayWeight` to control cloud power, the duration goal and earliness. Edit `hourlyEffort` for effort per driving hour, `regretWeight` for regret against home and `maxOutboundDriveSeconds` for the cap. The fixture records an example preset. The ranker has no provider or persistence dependency.
- Each cached visit may supply #730 `qualityIntervals` in epoch milliseconds. These are complete score inputs for the scheduled session. The ranker clips them to readiness, observing end and the common event window, then measures delay from the decision to the clipped start. Provide an empty array for a supported session with zero score. The caller establishes which intervals are supported and whether another factor has already accounted for cloud loss. Absent timings leave interval-based scores unresolved.
- For precomputed scores and sensitivity cases, supply `qualityScoreBounds` or omit them for [0, 1]. Reuse a `sharedQualityId` within the same scenario only when outcomes represent the same variable, with identical bounds. Explicit bounds stay fixed when the quality parameters change. The per-row `observation`, `qualityBounds` and `reasons` remain the #729 binary event results and logistics checks.
- Each away visit can supply `outboundDriveSeconds` and `returnDriveSeconds`, or an ordered `outboundDriveSecondsBounds` or `returnDriveSecondsBounds` for either leg. Include supported tail delays in the relevant legs or in paired scenarios, and supply a return time consistent with the cached itinerary. A missing leg has a zero lower bound and an unbounded upper value represented by `Infinity` in the JavaScript result. Home has zero driving burden. The cap passes a bounded outbound leg when the full bound fits, excludes it when the lower bound exceeds the cap, and otherwise leaves it unresolved. Outbound-only effort is a companion component. The ranking always charges both legs.
- An option excluded across all positive weight is kept with its reasons and omitted from the current comparison. An option with partial exclusion or unresolved logistics can prevent a sole winner. It stays unresolved until logistics are confirmed. Zero-weight rows remain visible and do not affect ordering. With no positive weight the ranker reports no ranking.

For each candidate, the score is weighted mean quality minus hourly effort times weighted mean round-trip drive hours minus regret weight times weighted mean positive home advantage. The means use the original total scenario weight. They describe quality and effort conditional on the cached itineraries when logistics are unresolved. The result exposes each candidate's eligibility weights and unresolved quality weight. Compare candidates in each matched scenario before averaging. Shared quality cancels in the paired difference, and paired regret uses the same home variable throughout. Unknown outcomes in different scenarios and independently bounded legs admit independent extrema. Ties and definite leads use an absolute tolerance of `1e-12`. Rank bounds count definite and possible pairwise leads, allowing tied ranks. These bounds can be conservative across several rivals because pairwise extremes need not occur together. Component dominance uses paired quality, driving burden and regret with at least one strict guaranteed improvement, and is recomputed on each call. The module retains dominated options for later edits.

## Offline acceptance

Run from the repository root.

```sh
node --test poc/map/server/avalon/test_trip_limits.mjs poc/map/server/avalon/test_trip_quality.mjs poc/map/server/avalon/test_trip_ranking.mjs
python3 -B docs/experiments/34-paired-outcomes/check.py
git diff --check
```

| Test | Expected | Observed |
|---|---|---|
| Same start and travel, strictness 1 | 16 vs. 12 weighted minutes, cloudy option wins | 16 vs. 12, cloudy wins |
| Same cache, strictness 5 | 6.5536 vs. 12 weighted minutes, clear option wins | 6.5536 vs. 12, clear wins |
| Cap 30 minutes, then 60 minutes | 60-minute outbound trip excluded, then restored at equality | Excluded with `OUTBOUND_CAP_EXCEEDED`, then restored |
| Paired scores at round-trip effort 0.08 and regret weight 0.5 | Drive minus home [−0.20, +0.06], no sole winner | [−0.20, +0.06], both rank bounds [1, 2] |
| Loss of return evidence or supported return tail | Unknown upper burden retained, 1–2 hour return tail can reverse rank | Missing leg unbounded, bounded tail gives net [−0.02, +0.02] and open rank |
| Equal net scores | Both candidates tied for first | Both retained with rank [1, 1] |
| Duration goal, earliness and hourly effort | Individual edits can each reverse a preference | Increasing each independently moved the lead from cloudy to clear |

The four paired rows give the drive-minus-home contribution before driving effort as 0.24, −0.18, [−0.18, +0.08] and 0. The final row shares its unknown outcome. Subtracting 0.08 after aggregation produces the expected interval. The outbound-only component is 0.04. All 28 focused tests and both #34 baseline checks passed. The suite also checks stale logistics, cap-straddling bounds, zero weight, and rejection of inconsistent shared bounds.

## Handoff and limits

M5.7.5 can use the scenario reason rows, component bounds and possible-best IDs to explain the ranking. M5.8.3 can reuse the fixed-schedule scorer and sensitivity cases. This synthetic v3 preference score has a separate contract from v4 policy comparisons and resolved transmission. There were no provider reads, downloads or cloud costs. Integrated replay with retained timing and access, verification of cloud-loss attribution, and observation of real sessions remain open. These cases provide no measured forecast skill or calibrated trip probabilities.
