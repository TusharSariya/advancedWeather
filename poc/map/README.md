# Advanced Weather local app

The app opens the Avalon forecast map using retained local weather records. The Explorer and Jupiter walkthrough also include labelled synthetic examples.
Tested prerequisites: Python 3.14.3, Node 26.5.0, npm with the committed lock,
Chrome 159.0.8154.113. Python and web dependencies are exact-pinned in their locks.
Installation needs package registries; subsequent offline checks need no providers.
From repository root:

```sh
python3.14 -m venv poc/map/server/.venv
poc/map/server/.venv/bin/python -m pip install -r poc/map/server/requirements.lock
npm ci --prefix poc/map/web
python3 poc/map/run.py
```

The default map at http://127.0.0.1:8000/ reads retained basemaps locally.
The explicit `/explorer` route sends viewport requests to OpenFreeMap unless `?offline=1` is supplied.
Review [provider intake](web/README.md) before an authorized live session.
Offline option: http://127.0.0.1:8000/?offline=1 uses a source-free controlled
style, so it cannot establish geographic alignment. No GPS or private position
storage is used. Stop with Ctrl-C. Bind is loopback only; `--port 48320` changes it.
The launcher generates an absent scene, validates an existing scene, builds the
client, then replaces itself with the server. It never silently repairs corrupt
input. Missing dependencies, invalid files and occupied ports exit nonzero with
`Startup failed`. Use `--scene-dir PATH` for another generated scene. Restore
invalid fixture files deliberately with the generator before restarting.

## Reproduce verification

From repository root (Chrome must already be installed):

```sh
npx --prefix poc/map/web playwright test -c poc/map/e2e/playwright.config.ts
node --experimental-strip-types --test poc/map/web/src/frames/controller.test.mjs
poc/map/server/.venv/bin/python -B -m unittest poc.map.server.test_server -v
python3 -B -m unittest discover -s poc/map/scene -v
(cd poc/map/web && npx playwright test -c src/weather/browser.config.ts)
(cd poc/map/web && npx playwright test -c src/controls/browser.config.ts)
(cd poc/map/web && npm test)
git diff --check
```

The first command starts the built product and real API on 48320, with no reused
server, blocks every other browser origin and follows canonical frame URLs.
Fault tests intercept selected local responses; ordinary cases use real files.
Artifacts use a fresh temporary directory outside version control. Lower-level
suites supply independently indexed geographic/pixel checks and deterministic
render/load deadline faults. [Evidence and limits](../../docs/experiments/newfoundland-map/README.md).

## Complete M2 offline walkthrough

Use the [clean-start walkthrough and eight-demo evidence matrix](../../docs/experiments/m2-walkthrough/README.md)
for weather, sky, terrain, site comparison and the retained M1 trip handoff.
It separates the normal production product from the DEV-only lab and documents
M3 units, provenance and missing-evidence requirements. Its isolated integration
command is:

```sh
poc/map/web/node_modules/.bin/playwright test -c poc/map/e2e/m2/playwright.config.ts
```

## Integrated forecast map

`python3 poc/map/run.py` now opens the Avalon forecast map on the main server. Use `--basemap-dir PATH` for an existing private retained basemap directory, or set `WEATHER_BASEMAP_DIR`. The default private location is `~/.local/share/advancedWeather/basemaps`. The app reads the existing local weather cache and never acquires provider data during navigation. Missing or expired samples appear unavailable. Forecast dates are retained snapshots and require an explicit operator acquisition to change.

The timeline uses one thin neutral scrubber rail with a visible handle and date labels. Layer colors remain in the point graphs; the rail carries no availability bands. The slider keeps its full hit area, arrow-key hourly steps and Page Up/Down daily steps.

The header opens the existing Explorer and the illustrative Jupiter walkthrough. `/explorer?offline=1` preserves the synthetic scene and existing source panels. The walkthrough links to the failure and sharing example. Every view runs on the same loopback port. Existing root URLs with `offline` or `forecast` parameters continue to open the explorer.

Install the server lock using the documented Python 3.14 environment. The lock includes NumPy and ecCodes for native cached GRIB decoding. Run `PYTHONPATH=poc/map/server poc/map/server/.venv/bin/python -B -m unittest poc.map.server.avalon.test_integration` for integration smoke checks. The previous design study remains archived under `docs/experiments/map-first-review`; main runtime adapters live under `poc/map/server/avalon`.

## Map controls

Map uses the full viewport. Layers opens the drawer, and Pin keeps it available while you configure weather. Graphs expands the bottom timeline, whose handle can be dragged or adjusted with arrow keys. Hide collapses it to a time indicator. F or Focus map enters focus mode, and Escape returns to the prior layout. More opens the Explorer and Jupiter example. The app remembers panel preferences on this browser. See [integration evidence](../../docs/experiments/map-overlay/README.md).

## M6 walkthrough and release evidence

For the full Milestone 6 observing-trip walkthrough (planning all 10 event classes, on-demand weather refresh, Design A trip-hidden comparison, V4 uncertainty/abstention, legal parked-stop recompute, explicit `#739` replay fallback, open ADR 0002 release gates, and clean-checkout verification commands), see [M6.7.3 walkthrough and release evidence](../../docs/experiments/m6/7/3/README.md) and the [M6.7 epic index](../../docs/experiments/m6/7/README.md).
