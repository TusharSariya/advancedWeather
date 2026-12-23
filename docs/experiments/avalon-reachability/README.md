# Avalon reachability replay

[Issue #717](https://github.com/TusharSariya/advancedWeather/issues/717) combines the [Trip origin controls](origin/README.md), [access replay](access/README.md), [timed paths](paths/README.md) and [observing windows](windows/README.md). In Avalon, open **Trip** and use **Simulated access evidence**. Set St. John’s as the origin and Whitbourne as the destination to see the independent public road-model comparison. The fixed simulation uses one UTC decision, deadline and phase timeline for stay, leave now and leave later. The forecast timeline retains its own selection and provider values.

## Simulation

The cases use the [#33 synthetic comparison](../33-trip-options/README.md) as adapted by [#716](windows/README.md). They use opaque endpoints and schematic route bands. Chart positions come from UTC elapsed time, and the display uses `America/St_Johns`.

| Case | Expected | Replayed |
| --- | --- | --- |
| Baseline | Leave now at 20:00 NST. Return by 22:30. | Observe 21:00 to 21:20, with 95 driving minutes split 40 outbound and 55 return. |
| Fixed delay | Leave 15 minutes later. | Observe 21:15 to 21:20. Five minutes fall below the ten-minute continuous minimum. |
| Separate visit phases | Distinguish driving from readiness and exit work. | 5 minutes parking, 5 walking in, 7 setup, 3 cooldown. After observing, 7 packing, 6 walking out and 2 exiting. |
| Missing parking permission | Withhold away windows and name the missing confirmation. | Immediate option requires confirmation. The delayed option falls short of the minimum and has no verified away window. Both give the parking reason. |
| Known gate closure | Exclude both away options. | Gate closure blocks the proposed visits. |
| Gate closure first received at 20:01 | Preserve the full 20:00 decision. | The route and window results match baseline. |

The 20:00 decision is December 22, 2026 at 23:30 UTC. The 22:30 home deadline is December 23 at 02:00 UTC. The attainable intervals concern route timing and access under fixture assumptions. Actual observing conditions require separate evidence.

## Retained provenance

- The public source for `GET /avalon/reachability` is the [#738 retained OSRM summary](../m5/693-acquisition/738-routing/reference.json). Its source edition is `newfoundland-and-labrador-261201.osm.pbf`, replicated December 1, 2026 at 20:58:13 UTC. It preserves 4,179.7 s and 89,819.2 m from St. John’s to Whitbourne, and 4,112.2 s and 88,619.2 m in reverse. The anchor offsets are about 12 m at St. John’s and 491 m at Whitbourne. The API adds public IDs and the browser uses only public preset IDs to choose the displayed ordering. Static results establish modeled driving time at the source edition. No geometry, current traffic or visit-specific access qualifies for a real route overlay.
- [#472](../m4/routes/README.md) has no qualifying route-provider SQLite records. Its retained documents leave current nighttime parking, gate and exit permission unresolved. Weather is the SQLite trace in this experiment. The public WeatherNext 3 total cloud frame at December 23 00:00 UTC is read from `wx654-frames` in the permitted M4 cache, returned by `/frame`, and displayed in **Trip** as the Whitbourne cell. The check compares source initialization, valid time, receipt, revision digest, cell values and unit. Cell 295 gave 98.38607907295227% in SQLite and the API, displayed as 98.4%. The record receipt was December 22 at 22:10:32.728599 UTC (run initialization 00:00 UTC). The frame digest was `2200eb55d95f1aae108ab920262f262a63d099683fd8a4532a5583a4970e47eb`. The replay panel reads no weather samples and does not write to the weather timeline.
- The browser makes one parameter-free public evidence request on opening Trip. Private origin snapshots stay in browser memory. A private point can still be used in Trip, with route evidence shown as unresolved. Clear or correct the origin to discard the previous comparison. Manual controls remain available after a denied location request.

## Trip handoff

Use the browser replay export `replayReachability(publicRecords, caseId)` for the #716 result, including plan and scenario IDs, UTC attainable intervals, known route steps, reasons and completeness. `routePhases(plan)` projects the chosen interval onto the shared decision-to-deadline axis. `publicRoadComparison(road, trip)` matches the static records in page memory and returns a reason for unresolved origins. Keep the simulation, static model and displayed weather records independently attributed.

## Offline rerun

From the repository root, run the focused component and dependency checks. Expect 31 passes.

```sh
node --test poc/map/server/avalon/test_reachability.mjs \
  poc/map/server/avalon/test_trip_windows.mjs \
  poc/map/server/avalon/test_timed_paths.mjs \
  poc/map/server/avalon/test_site_access.mjs
python3 -B docs/experiments/33-trip-options/proof.py
python3 -B docs/experiments/33-trip-options/integration.py
PYTHONPATH=poc/map/server python3 -B -m unittest m4.routes.test_routes
git diff --check
```

Start the loopback server with existing offline dependencies. Use a local permitted M4 cache with the retained WeatherNext frame. The independent check opens SQLite in immutable read-only mode.

```sh
PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.app --port 49717
# Separate terminal, with Playwright and Chrome already installed.
BASE_URL=http://127.0.0.1:49717 \
  AVALON_RETAINED_CACHE="$HOME/.local/state/advancedWeather/m4-cache.sqlite" \
  PLAYWRIGHT_MODULE=../advancedWeather-M4/poc/map/web/node_modules/playwright-core/index.mjs \
  CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' \
  node --test poc/map/server/avalon/test_reachability_browser.mjs
```

The 31 Node checks, both #33 commands and four #472 checks passed. The browser suite passed three checks, including rejection of query parameters, cross-site calls and writes. Existing Compare, Sky, directional replay and member replay browser probes also passed at both sizes. The browser checks passed at 1366 × 826 and 320 × 680 and cover keyboard operation after simulated GPS denial, observed request and persistence boundaries, and the rendered retained sample. External browser requests are blocked. Phone hardware, screen readers, real routes, access on the proposed date, ferry and road status, observed drive times and forecast skill remain open. There were zero acquisitions and zero spend.
