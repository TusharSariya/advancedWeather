# Combined horizon integration

Dated 2026-12-21. Refs #4. The offline combined fixture passes its ridge, sea, unknown-sector and instrument-movement checks. The owner deferred panorama and field validation from the M1 release gate. This report now integrates #3 event geometry and #21 coarse terrain while retaining unknown local clearance.

Run from the repository root with Python 3.9 or newer.

```sh
python3 -B docs/experiments/4-horizon-integration/proof.py
```

The command checks [example.json](example.json) against a fresh computation twice, without modifying upstream files. It uses [#21's prototype](../21-horizon-mask/prototype.py), [#20's retained raster samples](../20-elevation-coverage/observed.json) and [#18's computed Jupiter tracks](../18-jupiter-track/tracks.csv). No dependencies, provider requests or spending are required.

## Combined cases

Both artificial sites use the same four UTC instants and invented low-target trajectory. The coastal fixture explicitly assigns a sea sector from 170° through 190° with observer height 2 m. The inland fixture has level ground there. Both contain the supplied ridge and tree and an unknown sector from 80° through 100°. These labels describe test environments, and make no geographical claim about the two demonstration sites.

| Case | Expected and observed |
|---|---|
| 5° point target behind north ridge | Hidden at both sites |
| −0.02° point target at 180° | Clear over synthetic sea, hidden over inland level ground |
| 5° target in incomplete 90° sector | Unknown at both sites, also unknown if raised to 80° |
| 5° point target at 45°, original position | Hidden by synthetic tree |
| Same target after 3 m east movement | Clear at both sites |
| 0.27° radius disk over sea with center −0.02° | Partial-or-uncertain |
| Incompatible paired raster CRS | Explicit rejection |

All 16 point intersections match these expectations. Every result carries the true bearing, elevation, bounds, controlling source, distance, coverage and instrument shift. Time is UTC. Local display should use America/St_Johns. The four invented instants span January 9, 2027, 20:30–20:33 local. All horizon heights and target angles are geometric and unrefracted. Ridge and tree bounds reuse the deterministic perturbations in #21. Sea geometry has an exact chosen height in this synthetic case and no measured uncertainty claim. Disk clearance uses #21's vertical-limb approximation, whose limitations remain applicable.

## Evidence and downstream interpretation

The retained #20 samples reproduce 363 paired-valid and 1,452 unresolved positions. Pair checks preserve the grid alignment and independent validity masks. Acquisition dates, CGVD2013 interpretation, raster units and unverified obstruction classifications remain documented in [#20's report](../20-elevation-coverage/README.md). This test performs no new datum conversion and does not infer a ray profile from these small windows. In particular, a coastal void remains unresolved, and the western sample is not assigned to Whitbourne.

The output also preserves every original #18 site, UTC, angle and AIRLESS convention while applying an explicitly synthetic coastal or inland mask. The geographic association is an invented scenario choice. This section demonstrates the target-to-mask interface, without establishing real clearance at St. John's or Whitbourne. No interpolation or minute-level celestial precision is inferred. The invented low-target trajectory remains a separate section of the output.

Consumers in #10 and #7 may treat `clear` as a synthetic geometric opportunity, `hidden` as geometric exclusion, and `unknown` or `partial-or-uncertain` as insufficient evidence. None establishes observing success, access permission, clouds or instrument quality. Preserve unknown outcomes in subsequent comparisons.

The existing [#21 report](../21-horizon-mask/README.md) and [merged prototype PR #205](https://github.com/TusharSariya/advancedWeather/pull/205) supply reproducible horizon evidence. #20's report records the completed source-coverage audit and its bounds. The owner deferred the independently aligned real panorama and its residuals to later field validation. This standalone combined fixture supplies no panorama residuals, measured forecast skill or real observing-site verification. Its passing checks establish the bounded offline integration only.


## Height, trajectory and coarse terrain integration

The proof also imports [#3 event geometry](../3-target-windows/proof.py) and [#21 coarse terrain comparison](../21-horizon-mask/coarse.md). The retained output includes all 22 site-specific Jupiter samples and the matching PVGIS terrain brackets. For each #3 trajectory point the integration checks exact agreement of site, UTC, bearing and elevation with the coarse comparison. Both sites still fail the ten-minute continuous goal and pass the accumulated goal for the two six-minute synthetic intervals. No new time interpolation is introduced.

Jupiter geometry retains the assumed 50 m ellipsoid observer height from #18. PVGIS reports a terrain-derived elevation whose compatibility with that observer reference remains unverified. The coarse comparison exposes the arithmetic center margin against terrain samples, while actual clearance, nearby obstructions and access stay unknown. Read #21's report for the coarse resolution and source limits. Positive terrain margins do not establish a clear local sightline. The tests explicitly preserve these unknown and unverified fields in every row.

Observed verification on 2026-12-21 includes deterministic output reproduction, 16 synthetic point cases, 22 coarse comparisons, four matching event-trajectory points, the two event rules and rejection of incompatible raster grids. Panorama residuals and true observing-site verification remain absent. These are documented follow-up limits under the revised release scope.
