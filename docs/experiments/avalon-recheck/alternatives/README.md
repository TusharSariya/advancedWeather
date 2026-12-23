# Avalon timed recheck alternatives (#733)

The [pre-departure replay](../../../../poc/map/server/avalon/recheck_routes.mjs) extends the [#33 synthetic comparison](../../33-trip-options/README.md) using the [#716 trip-window occupancy contract](../../avalon-reachability/windows/README.md), [#715 timed directed roads](../../avalon-reachability/paths/README.md) and [#714 access evidence](../../avalon-reachability/access/README.md). The [fixture](fixture.json) supplies opaque nodes and synthetic clocks. The [test](../../../../poc/map/server/avalon/test_recheck_routes.mjs) constructs time-bounded evidence from that fixture and the existing simulated access template. This replay cost $0 and made no external requests.

## Simulated comparison

All clocks in the table use `America/St_Johns`, starting January 9, 2027, at 20:30. The common home deadline is 01:00 January 10 (04:30 UTC). The continuous observation requirement is ten minutes in the 22:00–22:20 gap.

| Action | Expected | Observed |
| --- | --- | --- |
| Depart home at 20:30, drive directly | Ready 22:00 with 20 minutes available at either branch | Matched. Drive 30 minutes on the common segment and 45 minutes on the chosen onward segment, then set up for 15 minutes. |
| Depart home at 20:45, drive directly | Ready 22:15 with five minutes available at either branch | Matched. Both fall below the minimum. |
| Leave home at the latest useful choice | 20:40 for both branches | Matched. Ready 22:10 and observe through 22:20. |
| Recheck at the stop after departing home at 20:30 | Legal occupancy 21:00–21:05. Both branches ready 22:05 with 15 minutes. | Matched. Both observe through 22:20, pack for seven minutes, walk out for six and complete exit in two. Branch A drives back in 80 minutes and reaches home at 23:55. Branch B drives back in 85 minutes and reaches home at 00:00. Total driving is 155 and 160 minutes respectively. |
| Choose an onward branch at the latest useful stop recheck | 21:10 for both branches | Matched. Access covers the extended 21:00–21:10 stationary interval, both branches retain ten minutes, and the abort remains feasible at 21:10. |
| Wait at home until 21:05 and drive directly | Miss the gap | Matched. Both branches would be ready at 22:35, with zero gap minutes. |
| Abort at the first recheck at 21:05 | Reach home at 21:35 after 60 driving minutes | Matched. The separate abort leg is 30 minutes. The stationary five minutes are separate from driving. |

Parking and walking in at the observing sites take zero minutes under the #33 fixture assumptions. Both phases remain explicit in the planner and occupancy. The test closes Branch A’s onward road to produce `SEGMENT_CLOSED`, removes Branch B’s gate record to produce `confirmation_required / UNKNOWN_ACCESS`, and extends a return past the deadline to produce `RETURN_NOT_FEASIBLE / AFTER_SEARCH_WINDOW`. Separate runs shorten stop permission and close the abort road. The adaptive options are withheld in both runs while verified direct departures remain available. A closure beginning during a proposed return shortens the usable gap. A gate revision released after departure and received at the first stop leaves the original snapshot unchanged.

## Handoff for M5.8.3

Call `planRecheckRoutes(input)` with the original `decisionAt`, common `returnBy`, `gap`, `minimumMs`, a versioned #715 graph, `home` graph node, `stop`, two `branches` and `fixedDepartures`. Use canonical UTC strings with optional millisecond precision and integer milliseconds for durations. The input contract and sample assembly are in the focused test.

- Declare the ordered `approachEdges` and `abortEdges` on the stop, plus the ordered `onwardEdges` and `returnEdges` for each branch. These identify explicit directed road legs. The observing-site entry and exit link to different road nodes in the fixture. Stop access uses the #714 contract, with its parking and stationary position covering the full dwell, zero-length walk and exit stages, and the declared stop road node used to enter and leave.
- The version 1 result records the graph version, evidence mode, original cutoff, gap, minimum, common deadline and one-minute search step. Retain these with each replay. Direct departures include the shared approach and omit the stop. `fixedDepartures` retains direct-departure feasibility and reasons at each requested clock. `branches` gives the last qualifying direct and supported stop choices for each branch, with full timing witnesses.
- `adaptive.rechecks` contains candidate actions keyed by recheck time. Use onward actions with `status: "feasible"` and the unconditional abort only when the row’s `support.status` is `feasible`. A withheld row can retain a verified abort leg as diagnostic evidence when the stop itself fails. The adaptive result is feasible when at least one supported recheck offers an onward choice. The first row and its exclusions are available as `adaptive.firstRecheck`. Verified actions include the shared, onward and return leg clocks and driving costs, site access witness, observing interval and home arrival. Abort driving totals include the shared leg.
- A feasible action’s reasons can describe rejected longer observing intervals. An excluded action’s reasons describe its failed timing or evidence checks. Sampled finishes run backward from gap end and include the exact minimum-duration endpoint. Recheck and departure clocks advance in one-minute steps; the latest choices are specific to that grid. Road and access records always use the original home cutoff. M5.8.3 can combine this feasibility evidence with separately timed histories for scoring an information update.

## Offline verification and evidence gaps

Run from the repository root with Node 26.5.0 and Python 3.

```sh
node --test poc/map/server/avalon/test_recheck_routes.mjs poc/map/server/avalon/test_trip_windows.mjs poc/map/server/avalon/test_site_access.mjs poc/map/server/avalon/test_timed_paths.mjs
python3 -B docs/experiments/33-trip-options/proof.py
python3 -B docs/experiments/33-trip-options/integration.py
python3 -B -m unittest discover -s tests
git diff --check
```

Observed 37 passing Node tests (nine for this replay), both #33 proofs passing, and eight passing repository unit tests. The table results and failure reasons are asserted offline.

The retained [#714 access evidence](../../avalon-reachability/access/README.md) leaves real nighttime access unresolved, and the retained [#715 route evidence](../../avalon-reachability/paths/README.md) supplies static road times. No field observation was collected for this replay. Real shared-segment, pull-off, dwell permission, turnaround, timed abort, onward branch, gate and return checks remain open. The replay assumes fixed phase durations, two declared road branches and a supplied observing gap. Forecast updates, visibility estimation, route discovery, navigation and live driving interactions are outside this experiment.
