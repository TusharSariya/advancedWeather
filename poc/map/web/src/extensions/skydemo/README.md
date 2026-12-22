# Integrated sky demonstration (#279, parent #258)

Open **Sky · Sky event demonstration** in the real explorer. Choose St. John’s or Whitbourne, a target, and use the map playback controls. The embedded dome is the existing #276 component; #277 registers the target adapter. #278 supplies the separately labelled invented Sun/Moon context. No external resources or new dependencies are required.

The event exercise is explicitly a separate invented track. Supplied rise, meridian transit and set occur at January 9 21:00, January 9 23:00 and January 10 00:30 in America/St_Johns. Native event buttons seek the existing map clock to frames 2, 10 and 16. No second valid-time state is maintained. The supplied above-20° interval is January 9 21:30 through January 10 00:00. These times are not computed events for Jupiter or any catalogue target. No uncertainty model is supplied; no bounded crossing or continuous visibility is inferred from retained samples. The maximum of the evening excerpt is never labelled transit.

The missing-bracket option removes rise and the illustrative interval, marking both unavailable. The outside-coverage option puts transit at January 10 02:00 local and disables seeking to it. Unknown site/time or missing computed samples leave no current marker; 15-minute intermediate frames have no interpolated sample.

## Interface for #287

Import `skySelection` from `skydemo/model.ts` (also re-exported by `index.ts`) and pass the current `ExtensionContext` selection. It returns site, target (default `jupiter`), valid UTC, cutoff UTC, and separate unknown release/availability fields. Consumers should subscribe through the extension context and dispose their subscription. `suppliedEvents`, `eventState`, `illustrativeWindow` and `localTime` are reusable demonstration helpers. They do not provide event predictions or historical availability evidence.

## Reproduction

From the repository root:

```sh
npm ci --prefix poc/map/web
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/scene/generate.py poc/map/scene/output
npm run build --prefix poc/map/web
node --experimental-strip-types --test poc/map/web/src/extensions/skydemo/model.test.mjs
npx --prefix poc/map/web playwright test --config poc/map/web/src/extensions/skydemo/production.config.mjs
git diff --check
```

Chrome is required. The test starts its own production API on loopback port 49279, serves the built application, uses `?offline=1`, and blocks external browser requests. The missing-sample fixture intercepts only the local API response at 01:30Z. All other computed samples use the production API.

## Recorded results

- Build passed (existing bundle-size advisory only); two model tests passed.
- Integrated browser checks passed at 320, 375 and 1280 CSS pixels. Panel content stayed within its width. Event buttons were activated by keyboard Enter.
- At 22:00 January 9 (01:30Z January 10), both table and dome use St. John’s 95.842° / 24.141° and Whitbourne 95.137° / 23.589°, matching the requested rounded 95.8° / 24.1° and 95.1° / 23.6°. Switching town preserves frame 6 and UTC.
- At 00:30 January 10 (04:00Z), both towns’ displayed coordinates matched their production API records (rounded reference 131.4° / 47.3° and 130.3° / 46.9°).
- Supplied event dates and frame changes pass across local midnight. Missing rise/bracket and outside-window transit are disabled and explicit. Synthetic Sirius shows simulated provenance in the dome. Sun/Moon shows simulated context.
- Withholding the 01:30Z sample removes both current markers, shows “No exact sample” in text, and splits the trajectory into two SVG subpaths. At the intermediate 00:15 local frame, Sun/Moon is unavailable too.
- An initial test wrongly padded the one-decimal reference values to three decimals; it failed against the higher precision retained source. Assertions now check the source’s three-decimal display values.

These are fixture and UI checks, not field observations, forecast calibration, target visibility estimates, real rise/transit/set calculations, or a screen-reader audit. Release and actual availability remain unknown. All writes are confined to this extension directory; no CSV was introduced and there are no relative documentation links to validate.
