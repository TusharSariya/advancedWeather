# Avalon timed paths (#715)

2026-12-23 UTC. This experiment delivers a [local timed-path evaluator](../../../../poc/map/server/avalon/timed_paths.mjs), a [synthetic replay](../../../../poc/map/server/avalon/test_timed_paths.mjs) and a [public OSRM comparison](../../../../poc/map/server/avalon/test_timed_paths_osrm.mjs). It used the permitted #738 graph read-only in a disposable network-disabled container. Downloads, provider requests and incremental spend were zero.

## Timed graph handoff to #716

Call `findTimedPaths(graph, trip)` with the graph version, evidence mode, vertex IDs and directed edges. The trip supplies the original `decisionAt` and one request per leg. Each request has `from`, `to`, `departAt` and `latestArrivalAt`. Use the outbound road endpoint and the actual time and exit vertex after packing, walking out and leaving the site. Outbound and return are evaluated separately against their own times with the same frozen decision cutoff. Check the sequence of a specific outbound/return pair and the site occupancy in #716. [#714 site access contract](../access/README.md)

- Road edges carry a positive integer `durationMs`. Ferry edges carry directed sailing records through their edge evidence. For each edge, the caller supplies the normalized as-of snapshot for the requested vehicle and direction. A snapshot has an ID, `releasedAt`, `receivedAt`, `validFrom`, `validThrough`, `expiresAt`, and `closures`. Evidence issued or received after the decision is unavailable. Validity and expiry must cover occupancy. Road closures occupy half-open `[startAt, endAt)` intervals. An explicit closure overlapping traversed time excludes that route.
- Ferry snapshots additionally supply the complete set of known sailings for the coverage interval, with unique IDs, `checkInBy`, `departsAt`, `arrivesAt` and a Boolean `cancelled`. Arrival at check-in equality is allowed. Waiting counts from terminal arrival to sailing departure, including time spent checking in. Every usable sailing is explored. If the last sailing is missed, exclusion requires a status snapshot covering the rest of the leg window. Missing, malformed, unavailable or stale evidence yields unresolved results.
- The result returns graph version and mode, separate leg statuses, route IDs and UTC leg and step clocks. IDs encode edge and sailing sequences within the graph version. Driving, waiting, crossing and elapsed milliseconds are separate. Exclusions identify the attempted edge, entry time, evidence ID where known, sailing ID where applicable, and reason. `complete` indicates whether all explored choices were resolved within the declared graph and window. A leg can contain a feasible path and unresolved alternatives. A `static_model` result has status `modeled` and supplies reference timing only.
- The module uses plain JavaScript and an in-memory graph with opaque IDs. It performs no fetching, storage or coordinate operations. If connected to the [#713 origin controls](../origin/README.md), resolve private endpoints in browser memory and discard derived results on origin correction or clear. The current experiment has no UI hookup or private endpoint resolver.

This prototype enumerates simple directed paths, retaining slower feasible alternatives. It does not model repeated vertices, deliberate road waiting, booking, queue capacity or variable road speeds inside an edge. The search bounds each leg to 10,000 states and reports `SEARCH_LIMIT` when the result is partial. Use a bounded local graph. Conflict resolution and source-to-segment and vehicle matching happen before replay. Supply the prior known record when a late replacement exists. A missing road in the supplied graph cannot prove real disconnection.

## Simulated acceptance

| Case | Expected | Observed |
| --- | --- | --- |
| Directed primary paths and slower backups | Outbound 40 and 50 driving min. Return 55 and 65 driving min. | Matched. The main return leaves at 03:00 UTC and arrives at 03:55 UTC. |
| Shortcut closes during return traversal | Select the 55-minute detour ahead of the closed 45-minute shortcut. | Matched with `SEGMENT_CLOSED`. The shortcut becomes usable at the exact end of the closure. |
| Ferry check-in, cancellation and a later sailing | Keep check-in equality, exclude the cancelled sailing, separate driving from crossing and waiting. | Matched. The first feasible trip takes 70 elapsed min, with 35 driving, 10 waiting and 25 crossing. A slower sailing remains feasible. |
| Missed final check-in | Excluded with full sailing coverage and no alternative. | `NO_SAILING_IN_WINDOW`. Expiring the snapshot early yields `STALE_STATUS` and unresolved. |
| Missing return leg or status | The outbound stays feasible. Return stays unresolved. | Matched for absent leg, missing status, expiry mid-leg, malformed closure, and status received after the cutoff. |
| Independent exhaustive check | Timed path sets match for all 4,096 four-vertex directed topologies. | Matched, including empty, cyclic and disconnected graphs. An independent enumeration checks each simple path against a closure at three departure times distributed across the cases. |

## Retained public comparison

The offline probe verifies the existing graph against its #738 manifest, queries both directions with OSRM route steps and the distance/duration table, and confirms that the route and table summary matches the [retained reference](../../m5/693-acquisition/738-routing/reference.json). It represents each direction as a chain of OSRM driving steps with opaque vertex IDs, preserving direction-specific modeled travel. The zero-duration arrival maneuver is omitted. Elapsed equals modeled driving because the projection has no wait or ferry. The clocks below are hypothetical, using a cutoff of Dec. 23 04:00 UTC (Dec. 23 00:30 NST).

| Public leg | Dec. 23 depart → arrive in Newfoundland standard time | Step count | Expected OSRM route and table | Timed-path replay | Step distance sum → OSRM distance |
| --- | --- | ---: | ---: | ---: | ---: |
| St. John's → Whitbourne | 00:40 → 01:49:39.700 | 9 | 4,179.7 s | 4,179.7 s driving and elapsed (69.66 min) | 89,819.3 → 89,819.2 m |
| Whitbourne → St. John's | 03:30 → 04:38:32.200 | 8 | 4,112.2 s | 4,112.2 s driving and elapsed (68.54 min) | 88,619.1 → 88,619.2 m |

The 0.1 m differences arise at the precision of the rounded OSRM step distances. Both measurements use the same OSRM edition and profile. The probe checks the evaluator's directed timing and step accounting against the independent route and table totals from that engine. Full-topology route selection is tested on synthetic graphs. The public replay uses only the two selected chains and cannot establish real alternatives, current restrictions or observed travel accuracy.

The graph version is `osrm6-mld:newfoundland-and-labrador-261201.osm.pbf:1fe8a517634fcf42819febc5c9297265958e15ef8fecfea05425d1fd51f1d54f`. The final component identifies the graph manifest by SHA-256. The PBF replication timestamp is 2026-12-01 20:58:13 UTC. Town anchors snap 11.6 m from St. John's and 491.2 m from Whitbourne. The latter offset remains material for site access. Map data © OpenStreetMap contributors under ODbL. The graph, topology and raw maneuvers remain in local processing. [#738 source, attribution and provenance](../../m5/693-acquisition/738-routing/README.md)

## Offline rerun

From the repository root, use Node 26.5.0, Python 3.15.2 and the cached #738 container image. Use the verified existing #738 graph directory outside Git. The public case skips when the environment variable is absent.

```sh
node --test poc/map/server/avalon/test_timed_paths.mjs
AW_OSRM_WORKSPACE=/path/to/verified/738-workspace \
  node --test poc/map/server/avalon/test_timed_paths_osrm.mjs
```

The synthetic command passed all seven checks. The public command passed its single check and reported the same two driving totals and manifest version shown above. The #33 proof and integration, four #472 route checks, four #738 graph tests, and eight preflight unit checks also passed. The unrelated Sky View browser check requires its Playwright module and running server. The module was absent in this checkout and that check did not run through.

## Gaps for #472 and source views

The static model adds a qualified offline public routing comparison to the earlier [#547 source-50 panel evidence](../../m4/ui/source-50/README.md). Step projection cannot confirm safe travel, visit-specific endpoint legality, seasonal or temporary closure, vehicle suitability, actual traffic, cameras, real return conditions or field duration. [#532 road status](../../m4/ui/source-35/README.md) and [#533 ferries](../../m4/ui/source-36/README.md) still do not supply matched, current operational evidence for this replay. Real sailing and cancellation acceptance remains open. Keep the missing dated access, verified exit and traffic/camera checks open in [#472 routes and access](../../m4/routes/README.md).
