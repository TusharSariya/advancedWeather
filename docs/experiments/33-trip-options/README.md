# Synthetic trip routing comparison

Issue #33 experiment, 2026-12-21. Run from the repository root with Python 3.9 or later and system time-zone data.

```sh
python3 -B docs/experiments/33-trip-options/proof.py
python3 -B docs/experiments/33-trip-options/integration.py
python3 -B docs/experiments/33-trip-options/routing.py
```

The first command checks acceptance and negative cases. The integration command exercises upstream interfaces. The final command emits the deterministic machine-readable comparison retained in [expected.json](expected.json). The [fixture](fixture.json) uses public illustrative site labels and synthetic conditions. There are no provider requests or dependencies to install.

| Case | Observed result |
|---|---|
| Home | 20 usable minutes, goal met |
| Depart immediately | Ready 22:00 Newfoundland time, 20 minutes, goal met |
| Depart 15 minutes later | 5 minutes, goal fails |
| Add 15-minute drive delay | 5 minutes, goal fails |
| Return by 23:25 | Latest observing end 22:00, zero minutes |
| Closed route | Ineligible |
| Unknown gate | Confirmation required, unknown success |
| Backup second drive starting 22:10 | Ready after the gap, no rescue |
| Receipt after original cutoff | Changing visibility, delay and closure leaves original output unchanged |

All arithmetic joins UTC on 2027-01-10. Display conversion uses America/St_Johns, so the decision is January 9 at 20:30. The common visibility window is [01:30,01:50) UTC and the default return deadline is 04:30 UTC. Minutes are explicit, finite and nonnegative. Readiness sums departure delay, outbound travel, waiting, parking, walking, setup and cooldown. Latest end subtracts packing, return walking and return driving. Zero walking and parking are deliberate fixture assumptions. A continuous ten-minute goal uses merged overlapping intervals, so overlapping observations cannot double count and gaps cannot satisfy continuity.

The four equal-weight scenarios preserve identity across all three options. The storm scenario couples a 15-minute road delay to loss of clear sky. Closure and unknown access stay in the denominator of four. Each option reports success weight and unknown weight separately. Weighted nearest-rank p50 and p90 readiness include all planned arrivals, including ineligible scenarios. These are synthetic planned arrival quantiles. They do not establish actual reachability or forecast calibration. The paired table preserves unknown alternatives.

`evaluate(option, scenario, cutoff, return_by)` returns UTC readiness, observing cutoff, usable intervals and minutes, access, goal status and the limiting reason. `fallback` records the original output alongside a new evaluation at the supplied switch time. Its outbound duration represents the second drive. Forecast release and receipt must both precede that new decision. A later update cannot mutate the retained original. Reassess when access or visibility is unknown, and abstain from recommending an away option until the missing evidence exists.

The experiment uses the interface concepts from [#32 access](../32-access-evidence/README.md), [#19 event rules](../19-event-windows/README.md), [#16 cutoff](../16-snapshot-time/README.md) and the [replay proposal](../../rfc/0001-replay.md). Its visible intervals are synthetic outputs supplied at that boundary. The [integration proof](integration.py) consumes merged [#3 geometry](../3-target-windows/README.md), [#4 terrain](../4-horizon-integration/README.md) and #32 access functions. It checks both site trajectories with the two six-minute event intervals, preserving 12 accumulated minutes and a failed ten-minute continuous goal. Access reason codes map into routing states, including late evidence and closure. Coarse terrain clearance remains unknown and propagates to unknown routing success. Separate synthetic clear, hidden and unknown horizon holds exercise interval gating. These holds do not interpolate sparse target samples or establish minute-level field visibility. Panorama validation is deferred under the revised M1 scope. Verified full-visit access and local obstruction clearance remain unverified for real sites. #211 can consume this module and its explicit options while preserving the separate ensemble and scoring fixtures.

The proof passed the table above and additionally checked missing visibility, separated six-minute intervals, negative durations, repeated output and quantiles. No measured field observation, route safety claim or forecast skill estimate is made.

The scenario release and receipt gate covers access, drive delay and visibility together. Unavailable scenarios yield unknown access and success with the reason `scenario_unavailable`. Their readiness uses only the frozen option durations and excludes any unavailable delay. Option IDs, scenario IDs and weights are frozen experiment design inputs. Duplicate option and scenario IDs are rejected before pairing. The proof also checks that a closure received after the original cutoff can affect a subsequent switch decision.
