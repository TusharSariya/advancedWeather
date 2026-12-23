# Avalon trip preference replay

The [synthetic fixture](fixture.json) uses the grouped 20:15 local decision from #732 and the departure comparison introduced in the [#36 prototype](../36-trip-prototype/README.md). The fixture has one shared visual Jupiter scenario with 10, 20 and 60 usable minutes at Home, Nearby and Farther. It stipulates zero setup, timed access and departures 0, 20 and 60 driving minutes from Home. The standard example uses total cloud fractions of 0.35, 0.05 and 0.00. All joins use UTC and the panel displays Newfoundland local time.

| Preset | Goal scale (min) | Cloud power | Delay weight per hour | Drive cost per hour | Home net | Nearby net | Farther net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Quick | 15 | 1.5 | 0.10 | 0.35 | 0.294864 | **0.569135** | 0.538265 |
| Long | 60 | 5 | 0 | 0.15 | 0.019152 | 0.177348 | **0.482121** |

The expected values are 0.295/0.569/0.538 and 0.019/0.177/0.482 within 0.001. Quick favors Nearby by 0.030870 over Farther. Long gives more weight to usable time and cloud, and lowers the drive cost. It favors Farther by 0.104487 over waiting 15 minutes and then driving to Farther, and by 0.304772 over leaving now for Nearby. Driving minutes are shown for both legs. Only the labelled 20:15 example charges outbound effort alone. The default outbound cap is 60 minutes and the default regret weight is zero.

The separate binary event requires ten uninterrupted minutes. Waiting 15 minutes before driving to Nearby leaves 20:50–20:55 (five minutes) and fails this goal. The delay can still have a positive v3 preference score. Removing Home evidence suppresses both usable-time and paired preference gain claims. Expired traces and traces received after the cutoff are rejected before scoring. Closing Nearby access excludes it. Lowering the outbound cap to 30 minutes excludes Farther with the same ingested snapshot.

Run from the repository root.

```sh
DIRECTION_REPLAY=1 node --test poc/map/server/avalon/test_trip_{windows,options,limits,quality,ranking,view}.mjs
```

The component joins the [trip options](options/README.md), [hard limits](limits/README.md), [synthetic quality](quality/README.md) and [paired ranking](ranking/README.md). The test compares exact binary continuity and preset outcomes, checks both driving legs and replay identity across edits, and verifies access exclusions, cap exclusions, and stale, late and missing evidence.

The 48 focused tests passed, including #722's separate directional method records. The browser served one fixed replay request per page with a content-addressed synthetic snapshot ID. Both presets and manual edits reused that snapshot. Blank or invalid input withheld the comparison until corrected. Preset buttons worked by keyboard at 1366 × 826 and 320 × 680, with external requests blocked. The test also checked the forecast time, Trip origin, map selection and Compare town through view changes.

Start the app from the repository root using the local offline UV dependencies.

```sh
PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.app --port 49732
```

Run the browser checks in another terminal with existing Playwright and Chrome installations. Set `TRIP_SCREENSHOTS` to a writable folder to capture the preference panel.

```sh
BASE_URL=http://127.0.0.1:49732 \
  AVALON_RETAINED_CACHE="$HOME/.local/state/advancedWeather/m4-cache.sqlite" \
  PLAYWRIGHT_MODULE=../advancedWeather-M4/poc/map/web/node_modules/playwright-core/index.mjs \
  CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' \
  node --test --test-concurrency=1 poc/map/server/avalon/test_trip_view_browser.mjs \
  poc/map/server/avalon/test_reachability_browser.mjs
```

Thirty warm synchronous preset edits per viewport were timed from button dispatch to updated result text. The median was 0.2 ms on both viewports. The 95th percentile was 0.3 ms at both widths, with maxima of 0.4 and 0.5 ms. These timings exclude browser paint, startup and cold evidence ingestion. Captures show the simulation panel only, with no map or device data. [Quick desktop](captures/quick-1366.png), [Long desktop](captures/long-1366.png), [Quick phone](captures/quick-320.png), [Long phone](captures/long-320.png).

## Retained cloud context

A separate immutable SQLite read, the fixed Trip API response and the displayed text agreed on the WeatherNext 3 provider mean total cloud cover at Whitbourne. The 2026-12-23 00:00 UTC source value was 98.38607907295227% at cell 295 and appeared as 98.4%. The test also compared cell position, mask, unit, revision, record timestamps and payload digest. The `stats-v1` projection arrived completely at 22:10:32.728599 UTC before the 23:30 UTC historical cutoff. The release timestamp was unavailable. Expiry cleared the rendered value both during a visible panel's timer and when returning to Trip. This uses one retained public-town point and one instantaneous provider mean. The connection is immutable and read-only. There were no downloads or charges.

The [redacted combined trace](trace.json) records the scenario, versioned snapshot and preference IDs, both legs, paired comparison and binary event outcomes, with separate retained provider metadata.

V3 cloud-power scores are synthetic preferences. V4 decision claims require qualified paired logistics and instrument-specific observing evidence. Comparing this fixture establishes neither optical transmission nor observed forecast skill. Real access, multi-site continuity and matched home and away event evidence remain open. Phone hardware and assistive-technology usability remain unmeasured.
