# Avalon trip origin

[Issue #713](https://github.com/TusharSariya/advancedWeather/issues/713) · 2026-12-23 UTC

Trip starts with no saved origin. Choose St. John’s, Whitbourne, or the inspected weather point and activate **Set origin**. An inspected point can be a town, a manually placed pin, or a one-shot device fix. To correct the origin, choose the new source and activate **Set origin** again. **Clear origin** drops the saved snapshot and moves keyboard focus back to **Set origin**.

The destination defaults to a forecast preview that follows the inspected point. Choosing a town in **Destination** fixes the destination and keeps its readings in that town when the weather pin changes. Select **Follow weather point** to resume the preview. Origin controls live in Trip alongside the destination and replay window. The map’s existing location control still performs a separate one-shot fix.

## Browser-only handoff

[The trip model](../../../../poc/map/server/avalon/point_selection.mjs) exposes the current snapshot through `AvalonTrip.current()`. `origin.id` identifies a saved origin within the page lifetime and changes with corrections. `destinationId` is a public town ID or null in preview mode. `weatherSelectionId` tracks the picker’s revision independently.

The origin snapshot contains its kind, WGS84 longitude and latitude, public preset ID when applicable, and reported radius in metres and UTC fix time for a device fix. Its coordinates are copied when set. A later fix, pin, or view change leaves the snapshot in place. Clearing sets `origin` to null while the independent weather selection and public destination remain usable. Reload discards the trip state.

[Timed local routing (#715)](https://github.com/TusharSariya/advancedWeather/issues/715) can read these snapshots in browser memory. Any path or pending result derived from an origin must be discarded on clear or correction. #713 saves no routes. The Trip controls reuse the existing [point-evidence boundary (#703)](https://github.com/TusharSariya/advancedWeather/issues/703). Weather inspection resolves exact coordinates against local geometry and uses the existing model, field, grid version and cell ID contract for loopback forecast requests. Setting, correcting, or clearing origin makes no application request.

## Offline acceptance

| Expected | Observed |
| --- | --- |
| St. John’s origin and Whitbourne destination survive a change in weather point. | Passed at 1366 × 826 and 320 × 680 CSS pixels. The origin and destination IDs stayed fixed while keyboard selection moved the weather pin. Trip continued to display Whitbourne forecast fixture values after an explicit destination choice. |
| Manual selection remains available after denial. | Passed. Simulated denial left the town and keyboard pin controls usable. The same session replaced the town origin with a map-point origin and then a device-fix origin through explicit Set actions. |
| A 50 m fix preserves uncertainty and clears independently. | Passed. The saved origin reported 50 m and UTC fix time after switching weather to a public town. Clear removed the origin snapshot and its displayed uncertainty and retained the town destination. The Node case also checks detached coordinates and rejects an invalid correction. |
| App traffic, persistence, logs and exports stay free of private origin data. | Passed for the simulated workflow. Both viewports blocked external requests. Request bodies for weather contained only model, field, grid version and cell ID. The origin Set and Clear actions added zero requests. The probe checked the browser URL, history state, local and session storage, cookies, Cache Storage, IndexedDB, console and download events. Reload reset the origin and destination. The focused loopback log contained zero SQLite opens, outbound attempts, write requests or raw coordinates. |
| Keyboard use and overlay composition. | Passed in Chrome. The origin controls were reached with focus and Tab and activated with Enter. Clear restored focus to Set. Both viewports fit their width. The broader overlay suite passed all 40 cases, including the map at 320, 390, 1366 and 1440 CSS pixels. |

The [browser probe](../../../../poc/map/e2e/overlay/device-location.spec.ts) uses simulated geolocation, geometry, timeline and weather responses. The [forecast regression checks](../../../../poc/map/e2e/overlay/point-readings.spec.ts) use simulated forecasts. There are no retained or field observations in these results. Actual phone hardware, browser permission prompts, screen reader announcements, production retained forecasts, route computation and physical positioning accuracy remain unverified. Device-assisted network positioning is outside app control and was bypassed by the mock. The privacy check covers the app workflow and loopback boundary exercised here.

Zero downloads, provider requests or spend.

## Rerun offline

Use an existing environment with the [map server and browser dependencies](../../../../poc/map/README.md) and installed Chrome. From the repository root, start the real loopback asset server with its outbound network guard, plus a SQLite guard for the focused audit.

```sh
PYTHONPATH=poc/map/server:. python3 -B - > /tmp/avalon-origin-audit.log 2>&1 <<'PY'
import runpy
import sys

def deny_sqlite(event, args):
    if event == "sqlite3.connect":
        print("SQLite attempt blocked", flush=True)
        raise PermissionError("The origin replay does not open SQLite")

sys.addaudithook(deny_sqlite)
sys.argv = ["serve.py", "--port", "48974"]
runpy.run_path("poc/map/e2e/point-selection/serve.py", run_name="__main__")
PY
```

Run the checks in a second shell. The focused run expects 16 browser passes and no matching lines in the server log. The unit commands expect four Node and eight Python passes. The two coordinate strings in the audit are synthetic test values.

```sh
AVALON_REPLAY_URL=http://127.0.0.1:48974 \
  poc/map/web/node_modules/.bin/playwright test \
  -c poc/map/e2e/point-selection/playwright.config.ts \
  overlay/device-location.spec.ts overlay/point-readings.spec.ts
rg -n 'SQLite attempt|Outbound network attempt|"(POST|PUT|PATCH|DELETE) |(-53\.18|47\.38)' \
  /tmp/avalon-origin-audit.log
node --test poc/map/server/avalon/test_point_selection.mjs
python3 -B -m unittest discover -s tests -q
git diff --check
```

The rerun used Chrome 159, Playwright 1.66.1 and Node 26.5.0. For the wider overlay suite, replace the two spec filters with `overlay/`. Its integration tests probe server-backed cache gaps and exercised the SQLite guard, so the zero-attempt log assertion applies only to the focused run. Stop the loopback server when finished.
