# Sites to trip (#289, #260)

Choose **Sites → Sites to trip** in Explorer. The panel mounts the existing
[comparison](../compare/README.md), including both illustrative towns, unsupported
pins, synchronized UTC rows, active selection, removal and reset.

Choose the ordered origin and destination, then Preview trip switch. Cancel
preserves the comparison. Only St. John’s → Whitbourne is supported; identical,
reverse, unsupported and missing pins explain why the trip is unavailable.
The preview includes local date/time and UTC. Changed pins or shared selection
invalidate the preview. Access and local clearance are unknown.

## Receiver contract for #295

Import `registerTripReceiver` from `index.ts`. Register a synchronous
`(handoff: TripHandoff) => void` during activation and call its returned cleanup
on disposal. This connects the existing panel; no duplicate panel is necessary.
Alternatively, `mountSiteDemo(host, context, receiver)` supports an injected local
receiver. It returns cleanup for both comparison and handoff subscriptions.

`prepareHandoff(origin, destination, pins, selection)` validates the pair and
returns version 1, supported aliases, whitelisted scene/scenario/source/target/
cutoff/validUTC context, and resets `trip assumptions` and `trip results`.
It excludes coordinates, grid weather, active pin, generation and frame status.
Receiver must validate its own supported context before changing trip state;
throwing displays a failure and preserves comparison. No M1 write or navigation
is implemented here. Without a receiver confirmation is disabled and the UI
explicitly reports preview-only availability. A receiver installed after preview
requires another preview. Registration is single-owner; cleanup only removes
the same receiver.

## Reproduction and results

From repository root, using the pinned dependencies:

```sh
npm ci --prefix poc/map/web
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/scene/generate.py poc/map/scene/output
npm run build --prefix poc/map/web
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/sitedemo/production.config.ts
git diff --check
```

Chrome uses the built application and production Python API on loopback port
51289, offline mode, and aborts non-loopback network traffic. Expected and
observed: four tests pass, at widths 320, 375 and 1280. Keyboard Enter previews,
cancels, retries and advances to local midnight with focus preserved. At 22:00,
cloud is 80%/20% (60 percentage-point difference), Jupiter bearings are
95.8°/95.1°. Unsupported pin added before midnight has unknown evidence, never
inherits either town, and can be removed while active. Reset removes all rows.
Identical sites, reverse direction and missing pins show explanations; simulated
404 retains the other town's useful comparison. A local receiver double verifies
the exact context whitelist and rejects unsupported pairs. Build and whitespace
checks pass; build retains the existing large bundle warning.

These are simulated cloud inputs and computed retained celestial samples, not
field observations or measured forecast skill. No provider, GPS, billable
request or real route/access validation is performed. Actual receiver navigation
and trip reset belong to #295. Browser results cover Chrome only. No CSV changes.
