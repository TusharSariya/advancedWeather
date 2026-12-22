# Wind movement

Weather → Wind movement renders simulated surface vectors on the real map.
Static arrows point **toward** movement, not meteorological direction of origin.
Dots mean calm; missing either component omits that vector. Selected named sites
show computed speed and explicit movement bearing. Unsupported pins show unknown.
This is computed synthetic evidence, not observations or predicted cloud motion.

Import `mountWind` from `./layer` for a combined stack. Call
`mountWind(context, statusCallback)` only while active; it returns
`setAnimated(boolean)` and idempotent `dispose()`. Consumers own their activation
and pause controls. Status reports data loading/unavailability separately from
renderer unavailability. Mounting loads two surface component rasters through
FieldsClient, validates them, and samples nearest cells of the 256 × 256 grid.
`coastal-band-01` and `A` map to fixture A; `B` maps to fixture B. Other scenarios
are rejected. Active UTC comes exclusively from the extension selection; no replay
or availability inference is made. Release and actual availability remain unknown.

`vector` and `advance` in `./model` expose direction probes and displacement.
Particle seeds occupy a deterministic screen lattice, with no random inputs.
One animation second represents 600 physical seconds; the map projects geographic
displacement, so zoom and screen north are accounted for. Arrow length is symbolic.
Each paint clears the entire canvas. Pause, pan, resize and selection changes reset
phase, preventing trails from an older frame. Selection requests abort and discard
late results; disposal stops animation, subscriptions, requests and map listeners.
Static is the default for all users, including reduced motion. A preference change
stops animation. The user can explicitly start and pause via a native button.

From the repository root (dependency setup follows the project setup):

```sh
npm ci --prefix poc/map/web
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
node --test poc/map/web/src/extensions/wind/model.test.mjs
npm run build --prefix poc/map/web
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/wind/playwright.config.ts
git diff --check
```

Observed results: model test passed for +4/0 east, 0/+4 north, zero-speed calm,
missing east/north, nonfinite input, and repeatable displacement. Three browser
cases passed at 320/375/1280 CSS px using the real local API and map with
`?offline=1`; all external requests were blocked. They verify reduced-motion static
default, nonempty rendered vectors, keyboard start, pause with identical canvas
pixels across time, next-frame UTC update, map drag, panel cleanup and no document
overflow. Negative API 503 yields a data-unavailable message and no vectors.
Build and diff whitespace checks passed. No CSV or relative Markdown links.

Limits: no field measurements, calibrated motion, high-DPI export, screen-reader
session or performance benchmark. Approximate local tangent displacement is for
illustrative animation only. Browser pan checks assert lifecycle stability, not a
numerical geospatial accuracy bound. Frame changes intentionally clear the prior
vectors while data loads; no component fallback substitutes another scenario.
