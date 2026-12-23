# Avalon destination switching after an update

2026-12-23. [#735](https://github.com/TusharSariya/advancedWeather/issues/735)
compares a declared switching rule with fixed continuations at the same
stop and with the best option available at the original decision. The
[fixture](tables.json) and [focused replay](../../../../poc/map/server/avalon/test_recheck_policy.mjs)
use simulated scores, travel, access and forecast histories. This work
made zero provider requests and cost $0.

## Policy table

Freeze the rule before reading outcomes. In the calibration example, L
and H represent 0.25 and 0.75. The synthetic signal lookup uses the
snapshot selected at the recheck. It requires support at arrival and setup
and across the observing interval.

| History at the recheck | Declared action |
| --- | --- |
| LH | Continue to B. |
| LL, HL or HH | Continue to A. Equal forecasts break toward A. |
| Usable signal with no mapped distinction, or insufficient interval support | Continue to A. |
| Initial revision still selected, update expired, or validity ended before setup | Take the verified abort. A revision received too late to use leaves the prior selection in force. |
| Required feed absent, or no history for this decision clock | Take the verified abort. |
| Chosen branch unsupported under the route evidence or current outbound cap | Take the verified abort. |
| Legal stop or unconditional abort unsupported | Withhold the switching itinerary. |

The [policy module](../../../../poc/map/server/avalon/recheck_policy.mjs)
reads serialized [#734 `Replay.history`](../histories/README.md). The
selected snapshot reference, coverage checks and observable reasons drive
the fixture lookup. The focused test serializes the history from Python
and joins it on UTC with the [#733 route replay](../alternatives/README.md).
It shifts the route fixture by one day to align both synthetic clocks.
The #734 revision completed one minute after cutoff leaves the same
history and action even when its unseen ID changes. The local stop is
21:05 in `America/St_Johns`.

## Paired results

| Simulated check | Expected | Observed |
| --- | --- | --- |
| Informative signal, two equal-weight cases | Switching 0.80, best fixed at the stop 0.50, home 0.90 | 0.80, 0.50 and 0.90. The paired margins are +0.30 against either fixed continuation and −0.10 against home. |
| Same history with unseen A and B outcomes swapped | Same action | Matched. Cases with identical histories also choose the same action. |
| Uninformative signal | Maximum switching gain 0 | Switching reduces to a fixed action. Choosing A or B gives 0 and always aborting gives −0.50. |
| Equal quality 0.50, two equal-weight driving burdens | 90/0 minutes averages 45 and 90/60 averages 75 | 45 and 75 minutes. At 0.12 per driving hour and 0.12 per waiting hour for five stationary minutes, net scores are 0.40 and 0.34. The return leg contributes to the same driving total. |
| A clear first five minutes missed during the stop | Home passes, the selected stop continuation fails | Matched. The #731 score clips to the actual observing window, so the missed opening contributes zero to the continuation. |
| Unobserved selected outcome and a known failure | Keep both cases and share the uncertainty when actions coincide | Matched. The policy score is [0, 0.50]. The selected A and fixed A differ by exactly zero on their shared unknown case. |

The [two synthetic calibration tables](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646025)
assign each visible signal a quarter of the mass and divide that mass
evenly over its stated outcome pairs. Both tables have each site's
marginal calibration, marginal Brier loss of 3/16, all four outcome
pairs at 1/4, and four-category Brier loss of 33/64 under the product
forecast. Following the table changes only LH relative to fixed A.

| Joint model | Switching score before cost | Best fixed at same stop before cost | Switching minus same-stop fixed | Switching minus original fixed A, after 0.10 waiting cost |
| --- | ---: | ---: | ---: | ---: |
| I | 0.50 | 0.50 | 0.00 | −0.10 |
| II | 0.75 | 0.50 | +0.25 | +0.15 |

Those are two compatible examples, so the shared marginal evidence
leaves the sign unidentified. The conditional replay returns matched
case differences with no aggregate sign or best fixed action when the
joint weights are unavailable.

## Handoff to M5.8.4

Use `recheckAlternatives(routes, at)` to project one verified stop
clock and the declared original fixed departures. The original
comparison also includes home. The fixed same-stop set includes the
verified abort, even though it loses in the calibrated examples. The
route witnesses' occupied interval sets dwell and the road legs set
outbound and return driving. Supply one common event window, original
decision and return deadline. Model an observing fallback after an
abort explicitly if the plan includes one.

Feed `evaluateRecheckPolicy` whole cases with a unique case ID, a
preserved member ID, the eligible-clock history, projected alternatives,
and observed or simulated outcome evidence keyed by action. A member
can have several cases. Enter their split weights explicitly under a
documented joint model and review the returned member totals. Without
a joint model, use a null `weightBasis`. The output keeps conditional
paired differences, case IDs, member IDs and route and outcome reasons
for audit. The deterministic lookup tests a declared rule. Fitting a
rule requires separate work with independent held-out outcomes and a
fixed comparator.

The [#731 scorer](../../trip-preferences/ranking/README.md) supplies
quality, round-trip effort, home regret and hard outbound cap
checks. Hourly waiting cost applies to the deliberate dwell or
departure delay once. Score loss from a missed opening flows through
the actual observation window. Keep the optional #731 earliness
preference at zero unless the observer values earlier observation
separately from waiting effort. For the first synthetic table the
scores are already net under its assumptions, so the replay charges
zero additional cost. Preference edits rerun the full candidate set
using the same evidence. Report both paired baselines and withhold a
claim of gain when feasibility is unresolved, the best fixed baseline
cannot be established or the paired margin has no strict positive
lower bound.

## Offline verification

Run from the repository root with Node and Python 3.

```sh
node --test poc/map/server/avalon/test_recheck_policy.mjs poc/map/server/avalon/test_recheck_routes.mjs poc/map/server/avalon/test_trip_ranking.mjs poc/map/server/avalon/test_trip_quality.mjs poc/map/server/avalon/test_trip_limits.mjs
python3 -B -m unittest poc.map.server.avalon.test_recheck_history poc.map.server.avalon.test_timeline_index -v
python3 -B -m unittest discover -s tests -v
git diff --check
```

Expected and observed were 44 Node tests including seven policy
checks, 12 history and timeline tests, eight repository unit tests and
a clean whitespace check.

## Evidence still needed

The upstream [retained timing evidence](../histories/README.md#retained-evidence)
is separate from this simulation. A real timed pull-off, overnight
permission, abort and return evidence, paired updates at both
destinations and independent realized observing outcomes remain open.
No real joint distribution, fitted reliability, observed latency or
forecast skill was estimated. This replay covers one declared recheck
and a finite scenario table.
