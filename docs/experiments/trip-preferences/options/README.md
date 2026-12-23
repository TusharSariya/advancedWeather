# Reachable observing options and shared visibility

[Issue #728](https://github.com/TusharSariya/advancedWeather/issues/728), replayed December 23, 2026. The [Jupiter fixture](fixture.json) maps the [#33 plan timings](../../33-trip-options/fixture.json) and the [#211 synthetic replay](../../jupiter-trip-replay/README.md) into the [#716 planner](../../avalon-reachability/windows/README.md). The selected target is Jupiter, the observing method is telescope, and the origin is the opaque fixture site `home`. The shared decision was January 10 at 00:00Z (January 9 at 20:30 Newfoundland time), with a return deadline of 04:30Z (January 10 at 01:00 local). All contributing route, access and minute-level visibility evidence is simulated.

## Versioned plan and evidence table

[`buildTripOptions`](../../../../poc/map/server/avalon/trip_options.mjs) accepts `{target, mode, model, routing, scenarios, traces}` and returns `avalon-trip-options/v1`. Supply the #716 routing inputs once, excluding its `scenario`. Each shared scenario supplies `id`, an unchanged `weight`, outbound and return delay durations, and `snapshots` keyed by exact site ID. Supply an explicit `memberId` for member-based traces. Keep the full pinned identity stable across all sites and times. Scenarios with missing visibility retain their original weight.

The result preserves #716 plans, route alternatives, access occupancy, phase durations, timed source records, departures, readiness, packing, exit and the home deadline. Each scenario's evidence table has one row per plan and observing instrument, evaluated on the planner's `latest` verified witness. The planner retains other witnesses for a downstream schedule choice. The same verified witness may have too little useful observing time to meet the event minimum.

- Join on scenario, target, exact site, pinned snapshot, model, member and UTC support. Source release, receipt, complete receipt, cutoff and validity travel with accepted records. Frozen decision and source cutoff checks withhold late or insufficiently identified evidence. Rows also retain the trace's path, terrain, method findings and cloud loss attribution where available.
- [#722 directional replay](../../directional-visibility/README.md) visual and telescope results enter as point samples inside the half-open observing interval. A camera result requires the entire exposure to fit. A verdict on a single exposure leaves general observing coverage unknown. Only declared synthetic intervals in `avalon-stipulated-visibility/v1` populate continuous `intervals` in this experiment. An interval is clipped to readiness and the verified observing end. Gaps, masks and ambiguous overlaps remain unresolved. A null `usableMinutes` means some duration cannot be established. `knownUsableMinutes` retains the sum over supported passing spans.
- A scenario may supply a native M5.6 `path` and a pinned `pathIdentity`. Path records must match the scenario's full path identity and weight and be available at the original cutoff. Matching samples retain native intervals, masks, source records and position in `hourlyWeather`. The fixture's weather controls are independent invented hourly fractions at 01:00 and 02:00Z, including a masked away sample. The separate #33 stipulation grants clearance from 01:30 through 01:50Z, with other times set to fail for the telescope comparison. Cloud fractions and the [#34 paired example](../../34-paired-outcomes/README.md) supply neither this clearance nor its weight.
- For M5.7.5, select evidence rows by the requested instrument. Read `readyUtc`, `observingEndUtc`, `returnUtc`, `outboundDriveSeconds`, `access` and `intervals` as the scheduled visit fields for [#729](../limits/README.md). Map #716 `stay` to `home` and the two drive kinds to `away`. Keep the original #716 plan reasons and separate method coverage audit for explaining unresolved or excluded alternatives. Point and exposure records remain available for instrument-specific handling.

## Offline results

| Option | Ready UTC | Latest finish UTC | Home by UTC | Usable minutes, expected and observed | Gain over home | Ten-minute event |
| --- | --- | --- | --- | ---: | ---: | --- |
| Home | 00:15 | 04:20 | 04:30 | 20 | 0 | Pass |
| Leave immediately | 01:30 | 03:05 | 04:30 | 20 | 0 | Pass |
| Leave 15 minutes later | 01:45 | 03:05 | 04:30 | 5 | −15 | Fail |

Reversing site and time row order preserved matches. A replacement received at 00:10Z left the 00:00Z decision unchanged. A mismatched member, incompatible snapshot and missing receipt left the affected comparison unknown. Removing usable gate permission prevented the join. The actual #722 simulated replay joined the 01:30Z visual pass, camera unknown and telescope unknown to immediate travel. The delayed plan missed all three records. No method result contributed continuous minutes in that control.

Run from the repository root. The first command includes the actual #722 synthetic replay with locally cached Python dependencies. Omit the environment variable to run the fixture-only Node checks.

```sh
DIRECTION_REPLAY=1 node --test poc/map/server/avalon/test_trip_options.mjs poc/map/server/avalon/test_trip_windows.mjs poc/map/server/avalon/test_trip_limits.mjs
python3 -B docs/experiments/34-paired-outcomes/check.py
uv run --offline --with fastapi --with httpx --with numpy --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c python -B -m unittest \
  poc.map.server.avalon.test_directional_replay poc.map.server.avalon.test_scenario_paths
uv run --offline --with zarr==3.4.2 --with numpy==2.5.5 --with numcodecs==0.17.1 --with pyyaml==6.0.5 --with google-crc32c==1.9.1 \
  python -B docs/experiments/jupiter-trip-replay/check.py
git diff --check
```

All 30 combined Node tests and both #34 baseline checks passed. The directional replay and M5.6 path Python suite passed 10 tests with the optional retained native-cache test skipped. The #211 replay passed its deterministic provenance and mutation checks using the cached Zarr 3.4.2. The original Zarr 3.1.5 pin was unavailable offline.

The retained December HRDPS example in #722 establishes contextual cloud evidence and has unknown provider release and missing qualified directional method inputs. A retained-model joint comparison remains open, along with confirmed access, real setup and return times, continuous directional support and field validation. These simulations quantify neither provider forecast skill nor trip-success probability. Provider reads, downloads and spend were zero.
