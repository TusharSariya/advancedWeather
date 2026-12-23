# Avalon point selection replay

[Issue #680](https://github.com/TusharSariya/advancedWeather/issues/680) verifies the local Avalon points journey for [epic #672](https://github.com/TusharSariya/advancedWeather/issues/672). This replay uses retained provider forecasts and two synthetic non-town selections. It measures interface and source-cell parity at a fixed UTC instant. It measures no forecast skill.

## Local replay

Use the dependencies from the [map setup](../../../poc/map/README.md), an existing authorized campaign cache and both retained basemaps. Set `WEATHER_BASEMAP_DIR` if the basemap directory is outside the application's default location. Missing or expired inputs are a verification blocker. Preserve the original expiry times and use no provider fetch to fill a gap.

From the repository root, run the launcher in one terminal. It blocks Internet connections and name resolution through Python sockets and counts selected-profile cache hits without logging cell IDs or POST bodies.

```sh
umask 077
export AVALON_REPLAY_DIR="$(mktemp -d)"
export AVALON_REPLAY_URL=http://127.0.0.1:48980
state="$HOME/.local/state/advancedWeather"
shasum -a 256 "$state/m4-cache.sqlite" "$state/m4-budget.sqlite" >"$AVALON_REPLAY_DIR/db-before"
PYTHONPATH="$PWD/poc/map/server:$PWD" poc/map/server/.venv/bin/python -B \
  poc/map/e2e/point-selection/serve.py --port 48980 >"$AVALON_REPLAY_DIR/server.log" 2>&1
```

Use the same directory and URL in a second terminal. Run the phases in order on a fresh server without restarting it between the desktop and phone phases. Warm offline replay means the loopback server is available and loaded from the same retained records. It does not require a browser cache or a disconnected loopback interface.

```sh
poc/map/web/node_modules/.bin/playwright test \
  -c poc/map/e2e/point-selection/playwright.config.ts retained.replay.ts
poc/map/web/node_modules/.bin/playwright test \
  -c poc/map/e2e/point-selection/playwright.config.ts overlay/
PYTHONPATH="$PWD/poc/map/server:$PWD" poc/map/server/.venv/bin/python -B \
  -m unittest discover -s poc/map/server/avalon -t . -q
node --test poc/map/server/avalon/test*.mjs
state="$HOME/.local/state/advancedWeather"
shasum -a 256 "$state/m4-cache.sqlite" "$state/m4-budget.sqlite" >"$AVALON_REPLAY_DIR/db-after"
cmp "$AVALON_REPLAY_DIR/db-before" "$AVALON_REPLAY_DIR/db-after"
grep -c '^Selected profile cache hit$' "$AVALON_REPLAY_DIR/server.log"
grep -c '^Selected profile cache miss$' "$AVALON_REPLAY_DIR/server.log"
grep -c '^Outbound network attempt blocked$' "$AVALON_REPLAY_DIR/server.log"
```

Inspect the private server log for loopback-only access records, successful local assets and profiles, and absent raw fix coordinates. Verify that no database journal or WAL has been added or changed, and stop the loopback server after replay. The test fails for attempted off-origin requests and validates the exact contents of every cell-profile request. Keep browser artifacts, access logs and cache files local.

## Acceptance evidence

Tested application and checks at `e3f4c828f3d3037a187799a0530d93dec441aeb8`, based on `8a0871eff39663fe95ecf85e16902a45b823bb39`. The run used Chrome 159.0.8154.113, Playwright 1.66.1, Node 26.5.0 and Python 3.14.3. The companion verification passed 38 overlay cases, 48 Avalon Python cases and four Node cases. The follow-up cache-independent geolocation fixtures passed all 10 cases at `e69c11e328924b293056a09dc26afe1f04e9914b`.

The local application decoded the whole retained provider frame for each model and field at **2026-12-23 01:00 UTC**. The replay selected preset cells from the frame's site index and selected non-town cells independently using the provider footprints. It checked selected values, units, grid and cell IDs, receipt, initialization, wind components and the one-hour precipitation interval. It also compared formatted Map and Compare values and checked the selected cloud value in Trip.

| Point | WeatherNext 3 cell | HRDPS cell |
| --- | ---: | ---: |
| St. John’s | 252 | 2552475 |
| Whitbourne | 295 | 2494042 |
| Non-town map point | 298 | 2504207 |
| Non-town simulated device fix | 300 | 2514372 |

Cold desktop and warm phone each matched 40 readings across total cloud, wind, humidity, temperature and precipitation. For example, the map point showed 99.3% cloud and 0.045 mm precipitation in WeatherNext 3 and 89.8% cloud and 0.012 mm in HRDPS. The tests convert temperature to Celsius and use the magnitude of WeatherNext 3 mean wind components. A separate availability check reached the last timeline step beyond retained HRDPS records, then checked a location beyond the retained crop. Both displayed unavailable readings without borrowing a nearby cell. The [existing resolver checks](../../../poc/map/server/avalon/test_point_selection.mjs) cover shared edges and a masked boundary winner.

The browser journey covers clean startup and reload, both backgrounds, mouse or touch point selection, a keyboard-operated forecast cursor, and compact and expanded layout. The replay fits both towns before the click or tap to settle the map after navigation. Existing overlay fixtures cover keyboard point selection, narrow labels, permission denial, timeout, unavailable positioning, stale and canceled callbacks, and rapid A–B–A profile switching. These controlled races and permission errors use synthetic fixtures.

The attribution regression hit-tests all five satellite links and activates them by keyboard without opening external pages. It checks compact and expanded layout at 1366, 1440, 1280, 1024, 390 and 320 CSS pixels. Compact satellite view left 88.20% at 1366 × 768 and 90.23% at 1440 × 900 open, counting the point toolbar. At 1280 × 720 and 1024 × 768 the measured areas were 86.92% and 84.47%.

The browser privacy check inspects requests, request headers, history writes, console, cookies, session storage, local storage, IndexedDB and Cache Storage. Only the existing panel preferences persist. The loopback server receives the model, field, grid version and cell ID to answer a custom selection. Those IDs disclose a grid cell to that local process. They are absent from access-log URLs. No actual device coordinates were requested.

| Evidence | Cold desktop | Warm phone |
| --- | ---: | ---: |
| Browser loopback requests | 109 | 109 |
| Successful cell-profile POSTs | 20 | 20 |
| Projected cache misses | 20 | 0 |
| Projected cache hits | 0 | 20 |
| App provider requests | 0 | 0 |

The launcher logged zero server outbound attempts. Across 262 local access records, including control requests from the Playwright API client and the attribution check, the URLs contained no raw selection coordinates. SHA-256 sums of both SQLite files matched before and after replay, with no added journal or WAL files. Both forecast journeys and the attribution test passed.

## Limits and disposition

Chrome desktop and Chrome phone emulation exercise the app's geolocation callback. Operating-system permission prompts, network positioning and physical touch hardware were outside the approved scope. The socket audit covers Python-level socket events. The browser test blocks application requests outside loopback. The retained basemaps and forecast values are time-bounded inputs, so reproducing the run requires the same usable records.

Owner closure remains a separate decision.
