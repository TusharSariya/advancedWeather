# Moving front lab

Explicit development opt-in: open `/?offline=1&lab=1`, then Lab → Moving front
lab. This uses the real application, local production fields API, shared clock,
#274 comparison selection event and #296 Replay engine. Production builds do not
register the panel or import its simulation. No production-mode bypass of #296.

The moving-front experiment adds a three-column, ten-row synthetic band at rows
180–189. Its leading column is 220 + frame: 226 at frame 6 and 227 at frame 7.
Every event is evaluated by #296's deterministic Replay; no wall-clock randomness.
Coastal fog is a separate pink probe marker at cell (234,198), never a cloud
mutation. Base A/B coast readings at frame 6 remain 80/30%, a 50-point difference.
Hold B freezes both its base raster and band at frame 6; its original valid time
is reported separately. Use Front map scenario to inspect either overlay. Drop B
withholds its raster and difference until the next shared frame or reset.

`register(context)` is exported for development consumers; it requires `lab=1`
and returns panel cleanup. Listen on the app for `frontreport`: null invalidates
prior evidence immediately; a `FrontReport` contains simulated identities, valid
time, unknown base release/availability, the held B valid time, exact cloud-cell
changes, and the last 100 committed steps. The JSON is also on
`.front.dataset.report`. `weathercomparison` carries #274's selection intent.
Do not treat intent as readiness. The first frame has no preceding delta; missing
B has no invented cells. Events preserve A/a and B/b identity. `changes` in
model.ts compares validity as well as values. Fog is reported separately from
cloud changes. Reset clears history, cancels outstanding requests, pauses the
shared clock and seeks frame 6; a fresh frame-6 request may then commit. Closing
the panel removes resources and invalidates reports.

## Reproduce from repository root

```sh
npm ci --prefix poc/map/web
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/scene/generate.py poc/map/scene/output
npm run build --prefix poc/map/web
cd poc/map/web
npx playwright test --config src/extensions/front/playwright.config.ts
```

The harness runs the real API/production shell on 50297 and Vite development on
49297, blocks all external requests and uses installed Chrome. For manual use,
run `python3 poc/map/run.py --port 50297` from the root, and
`npm run dev --prefix poc/map/web -- --config src/extensions/front/vite.config.ts`
in another terminal. The development URL is
`http://127.0.0.1:49297/?offline=1&lab=1`.

Expected checks: three widths (320/375/1280), coast difference 50, leading columns
226/227, fog-only cloud delta empty, held B column 226, missing B difference
unavailable, reset while frame 8 is delayed cannot publish frame 8, unsupported
site clears reports, no horizontal document overflow, production panel absent
with or without opt-in. Build includes TypeScript checking. These are computed
fixture results, not field observations, forecast accuracy or calibrated odds.
No CSV or relative Markdown links are introduced. Full baseline raster changes
are included in temporal deltas; the band is an illustrative perturbation, not
an atmospheric model. Only A/B, the two named sites and shared frames 0–18 are
supported. No live providers or paid reads.

Actual final run: four tests passed, including keyboard Space fog toggling,
invalid frames (-1, 19, NaN, fractional), and exact unknown-to-known cell changes.
An initial harness race selected a site before the independently loading pins
extension initialized; the harness now waits for the last registered panel before
interaction. Build/typecheck and whitespace checks passed. No screenshots claimed.

Reports dispatch the complete exact change list; the DOM attribute contains only
the first 100 changes and `changedCellCount`. The visible list is paginated in
100-cell pages. Normal difference is withheld when held B has a different valid
UTC; both valid times remain visible. The panel suppresses underlying v1 weather
layers while showing its raster and restores their visibility on clearing/close.
