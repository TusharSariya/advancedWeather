# Synchronized site comparison

Open **Sites → Compare sites** in the production explorer. Add the illustrative towns or an unsupported point; existing session map pins also appear. The global map slider, scenario and target remain authoritative. Select or remove a site, or reset the in-memory comparison. Cards show each site's cloud and target bearings together. The keyboard-scrollable table compares simulated cloud over the complete shared Jan 9–10 Newfoundland window. Dates display in America/St_Johns; joins use UTC.

## Consumer interface

`loadComparison(selection, pins, signal, optionalDetailsAdapter)` returns a captured selection and per-pin details from #287. Failed sites remain present with null details. `cloudAt(details, frame)` validates simulated point identity; `difference(a, b, frame)` returns first-minus-second percentage points only for matching selection keys and evidence classes. Unknown sites are never ranked. `mountComparison(host, context)` exports the same panel for combined views and returns cleanup. Import computational APIs from `model.ts` or panel exports from `index.ts`.

Requests run only while mounted. Selection changes abort obsolete loads and clear prior values. Closing releases subscriptions and requests. No provider requests, persistent pins or observed forecast skill claims are introduced. Release and actual availability remain unknown for these simulated fields. Jupiter uses retained computed samples; absent exact-time samples remain unknown.

## Reproduction

From repository root, after the documented pinned web and Python dependency setup:

```sh
python3 -B poc/map/scene/generate.py poc/map/scene/output
npm run build --prefix poc/map/web
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/compare/production.config.ts
git diff --check
```

The suite starts the real production server on loopback port 51288, loads `?offline=1`, and blocks external browser requests. Actual result: four tests pass. At 320, 375 and 1280 CSS pixels, frame 6 shows 80% / 20%, 60 pp, and both computed Jupiter bearings. Keyboard activation of frame 14 advances the shared slider into Jan 10 and marks the synchronized row. An unknown third pin remains unknown; removing it removes its card. Reset clears the table. Withholding Whitbourne frame 6 suppresses the difference while retaining St. John's 80%. A mismatched-scenario unit case suppresses the difference. Build and whitespace checks pass.

Limits: no field observations, access validation, calibration or trip ranking. Missing target samples at intervening quarter hours are intentional and labelled. Large tables scroll within their labelled focusable region. No CSV files or new dependencies are changed.

Review checks additionally use populated 80/20 profiles to establish a positive 60 pp baseline, then independently mismatch the outer scenario, inner profile scenario, scene, profile cell, point cell and height. Each mismatch suppresses the difference. A current-time summary exposes the difference without horizontal scrolling at every tested width. Keyboard time selection restores focus to the rebuilt time button; a focus-in elsewhere cancels restoration.
