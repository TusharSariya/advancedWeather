# Avalon observing and return windows (#716)

2026-12-23 UTC. The [planner](../../../../poc/map/server/avalon/trip_windows.mjs) replays the #716 variant of the [#33 synthetic comparison](../../33-trip-options/README.md). The [fixture](fixture.json) uses opaque road and site identifiers and the [#714 synthetic access records](../access/simulated-access.json). The [focused replay](../../../../poc/map/server/avalon/test_trip_windows.mjs) sets the fixture validity through the shared deadline and introduces one change at a time. Downloads, provider requests and spend were zero.

## Simulated results

All table clocks are on December 22 in `America/St_Johns` (NST). The 20:00 decision is 23:30 UTC. The 22:30 home deadline is December 23 at 02:00 UTC. The fixture cap is 40 minutes of outbound driving, the fixed departure delay is 15 minutes, and the continuous requirement is 10 minutes.

| Case | Expected | Observed |
| --- | --- | --- |
| Stay | Home setup begins at 20:00 and the plan uses the same deadline. | Ready 20:00, latest finish and home completion 22:30, feasible. Home setup and packing are zero by fixture assumption. |
| Immediate departure | Ready 21:00, latest finish 21:20, return by 22:30. | Matched. 20 continuous minutes, exit 21:35, arrival 22:30 and zero slack. |
| Fixed delay | Five minutes remain, below the minimum. | Ready 21:15, latest finish 21:20 and arrival 22:30. Infeasible with `BELOW_CONTINUOUS_MINIMUM`. |
| Gate requires complete exit by 21:20 | Immediate departure leaves five minutes. | Latest finish 21:05, exit 21:20, arrival 22:15 and 15 minutes of slack. Longer finishes fail with `GATE_RETURN_BLOCKED`. |
| Gate record removed | Ask for confirmation. | `confirmation_required / UNKNOWN_ACCESS` with no verified observing end or home arrival. |
| Return closure | Recheck shorter and later finishes at their actual return departure. | Opening at 21:25 leaves return departures at and after opening viable for finishes from 21:10 through 21:20. In a separate replay a closure beginning at 22:25 limits the observing end to 21:15. |
| Shared delay scenario | Add five minutes before outbound driving and six before complete exit at each site. | Both away sites in `simulated-shared-delay` were ready 21:05 and had nine minutes through 21:14. The delay applied once in each leg phase and the gate covered the extra exit occupancy. |

The 20 minutes after outbound arrival comprise five parking, five walking, seven setting up and three cooling down. The 15 minutes from observing finish to the return road comprise seven packing, six walking out and two exiting. The [#715 route evaluator](../paths/README.md) preserves 40 and 55 minutes as separate driving durations. The [#714 site-access evaluator](../access/README.md) verifies the outbound road endpoint at arrival, parking from arrival until the vehicle leaves, both walks, setup through teardown at the observing position, complete exit and the gate. The cutoff stays fixed even when departure, exit or return moves. A new gate closure received after 20:00 leaves the 20:00 result identical.

## Handoff to M5.4.5, M5.7.1 and M5.8.1

Call `planTripWindows({decisionAt, returnBy, minimumMs, outboundDrivingCapMs, delayMs, scenario, home, sites, graph, finishStepMs})`. Times are canonical UTC strings and duration fields are integer milliseconds. `home` carries its ID, graph node, setup, cooldown and packing durations. Each away site supplies an ID, vehicle, parking, walking, setup, cooldown, packing and exit durations, and its #714 access document. The site document connects the graph through its `roadEndpoint` and `exit` components. Set the scenario ID and both delay durations, including zero. Replay scenarios with the same IDs across comparisons. The scenario is a frozen input; selection of as-of delays belongs to the caller.

- The result carries the route graph version and evidence mode, shared constraints and scenario ID. Each plan repeats the scenario ID for all its outbound and return alternatives. Plan IDs encode kind and site ID and stay stable across scenarios. Keep the scenario, plan and graph IDs together when storing a result.
- Each outbound alternative retains readiness, the timed outbound route and each sampled attainable interval. An interval includes the occupied access records, exit time and all known feasible return routes with their actual step clocks. Home arrival uses the earliest known return, with slack measured against the common deadline. For stay, home arrival means the time packing ends. The planner assumes the supplied stay location is usable at home.
- `latest` gives the latest verified finish on the search grid. `latestQualifying` gives the latest witness meeting the continuous minimum. `confirmation_required` preserves a potentially qualifying unresolved result. `complete` also marks evidence gaps when an alternative is already feasible. Reasons summarize constraints and evidence gaps encountered across the sampled alternatives.
- Feed the intervals into the downstream observing and preference calculations. The stored interval describes continuous time available from readiness; actual observation conditions still require their own replay. Use the fixed-delay and missing-gate variants as reproducible failure and confirmation cases.

Finish candidates advance from each ready time in steps of `finishStepMs` (one minute by default) and are checked separately. The planner handles sampled non-monotone return and access restrictions. The latest reported finish is grid-relative. A smaller step can resolve a missed boundary when the horizon permits it. The experiment is bounded to 24 hours and at most 1,440 finish checks per outbound alternative. It assumes fixed phase durations, start at readiness, and no optional wait before departure or on the road beyond the declared plan delay and the waits already modeled by #715. The result depends on the supplied graph topology and evidence coverage.

## Offline verification and remaining evidence

Run from the repository root with Node 26.5.0 and Python 3.

```sh
node --test poc/map/server/avalon/test_trip_windows.mjs poc/map/server/avalon/test_site_access.mjs poc/map/server/avalon/test_timed_paths.mjs
python3 -B docs/experiments/33-trip-options/proof.py
python3 -B docs/experiments/33-trip-options/integration.py
python3 -B docs/experiments/m4/prerequisite-10/proof.py
python3 -B -m unittest discover -s tests
git diff --check
```

All 28 Node checks, the three #33 and #10 proof and integration commands, and eight repository unit checks passed. All seven relative links resolved and the staged diff passed the whitespace check.

The retained access research leaves nighttime parking and exit permission unresolved at the public examples. The retained #715 OSRM comparison supplies static reference timings. The planner requires operationally timed routing evidence to qualify an away plan. No retained field visit was evaluated for this report. Keep real parking, walking, setup, cooldown and return durations, qualified gate permission, traffic and winter access, and downstream Trip integration open.
