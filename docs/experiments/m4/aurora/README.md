# Aurora evidence - issue 468

2026-12-22. Local implementation with a root-acquired real retained OVATION sample. No observing success percentages or forecast-skill claims. M3 total-cloud values are unchanged; no common real aurora/cloud validity hour was established.

The Aurora evidence panel exposes camera, visual and telescope selection, readiness in UTC, America/St_Johns display, and keyboard-operable evidence disclosures. The server uses the #458 source/region/valid/receipt index via `Cache.versions`. It never acquires data. All nine scoped rows have explicit unavailable states. OMNI and historical community reports remain retrospective; cameras, magnetometers, solar wind and event reports are supporting measurements, not local visibility forecasts.

The 22:00 NST target (01:30Z) is rejected when readiness is 23:10 NST (02:40Z). Cache retention expiry is checked at readiness and cutoff. Receipt and release must precede the cutoff. OVATION observation and forecast times are separate; the JSON grid alone does not establish its driver mode. Therefore even a valid grid remains supporting evidence with unknown local outcomes.

## Proposed manual capture (root only)

Official [product documentation](https://www.swpc.noaa.gov/products/aurora-30-minute-forecast) links `https://services.swpc.noaa.gov/json/ovation_aurora_latest.json`. The [NWS disclaimer](https://www.weather.gov/disclaimer) permits attributed public-domain reuse without charge, with no implied endorsement or presentation of altered material as official. Checked 2026-12-22; historical inventory audit dates unchanged.

One anonymous HTTPS GET, Accept application/json, no credentials, no redirects or retries, maximum 8 MiB and 30 seconds. Stop on unexpected content, terms or size. No numerical service limit or header-specific requirement was established by documentation. Local retention proposal: 24 hours; forecast validity is its Forecast Time instant, never its retention deadline. Root must review and perform capture through the shared controller. Worker requests: zero; bytes: zero; cost: zero.

Key: source swpc-ovation, initialization Observation Time, valid Forecast Time, revision SHA256 of complete bytes, member deterministic, field aurora, level ionosphere, geometry global-grid, region global, release null unless separately verified. Timestamp/digest key values cannot be known before capture. Rights metadata must preserve attribution and separate permitted storage from forecast usability. No provider payload is committed.

## Reproduction and limitations

`npm ci --offline --prefix poc/map/web --no-audit --no-fund`

`PYTHONPATH=poc/map/server python3 -B -m unittest discover -s poc/map/server/m4/aurora -v`

`npm run build --prefix poc/map/web`

`poc/map/web/node_modules/.bin/playwright test -c poc/map/e2e/m4/aurora/playwright.config.ts`

Tests cover past readiness for each method, all missing rows, malformed local input and browser keyboard controls with a clearly synthetic API response. Browser responses are synthetic; the real age measurement is the separate retained-cache read below. Real indexed cache read repeated successfully without acquisition; original receipt 2026-12-22T15:09:42.979643Z, index receipt 15:09:51.530908Z, observation 15:03Z, validity 16:25Z. At the 15:10Z replay cutoff observation age is 7 minutes. Native nearest-neighbor intensities are 0 at (307,48) for St. John’s and (306,47) for Whitbourne. These are not success probabilities. The driver method remains unknown. Root reported 918379 bytes and 65160 unique points. Digest fec77a8cf7e40f85fda537c9ec4d07d2449639e836428ba3f1e9ec123d57f261. Local retention 24h; cache GET opens SQLite mode=ro, checks actual current retention expiry, and rejects future cutoff spoofing. Additional fixtures verify stale retention and late receipt. No cloud dependency or Python package installation is needed for these standard-library unit tests. Full API runtime integration remains to be verified by orchestration.

Final review checks: seven unit tests pass, including incomplete/duplicate/noninteger/malformed grid rejection and setup-before-cutoff rejection. OVATION is usable only after verifying the complete 360 by 181 grid, exactly 65160 unique integer longitude/latitude pairs. Missing cells cannot silently select a more distant cell. A repeat real read verified exact original/indexed receipts and native cells (307,48,0) and (306,47,0). Browser navigation uses `?offline=1` with a non-local request abort guard installed before navigation; one keyboard test passed with zero external attempts. Future readiness remains a legitimate planning input; future cutoffs are rejected and setup must be at or after cutoff.

Human-facing review: replaced JSON display with labelled provenance, local times, age, NOAA attribution, an intensity caveat and a native town table. Retained selection survives the initial subscription callback and method changes. Actual server verification used the offline locked Python environment, `PYTHONPATH=poc/map/server python3 -B poc/map/run.py --port 49567`, then `node poc/map/e2e/m4/aurora/real.mjs`. At both 320px and 1280px the real two zero intensities rendered and remained after selecting camera, with zero external attempts. No provider calls were made.

## Regional grid display

The provider display update clips the validated global sample to 300–315° native longitude and 42–58° latitude, returning 272 unchanged intensities at signed longitudes −60 to −45°. The map uses one-degree display cells centred on these sample coordinates. These cell footprints are an application display convention. They do not imply finer spatial resolution. No interpolation is performed. Dark blue represents zero, green 50 and yellow 100, with a labelled 0–100 legend. Fit OVATION region frames the clipped grid. The town readings remain available in the table.

The existing source, timestamp, receipt, retention and malformed-grid checks run before producing regional cells. Changing readiness immediately removes the layer and markers. Invalid and past selections leave no stale evidence visible. The map overlay is removed when the panel closes. Other required source products and unknown local visibility remain open for #474 and #475.

Verification on 2026-12-22 passed the TypeScript/Vite build and seven server tests, including exact clipped endpoints and count. The retained-cache browser check passed at 320 and 1280 pixels with keyboard fit, method change, past readiness, marker cleanup, overflow and zero external request checks. Run the server on port 49468 and execute `node poc/map/e2e/m4/aurora/real.mjs`, or set BASE_URL to the isolated local server. No downloads or new costs were incurred. Prior evidence above remains historical.

Review correction preserves the existing Fit OVATION points action and adds a separate Fit OVATION region action. The panel listens for style completion and retries on map idle when the grid has not yet been installed. Both listeners are removed on unmount. A visible overlay status uses MapLibre rendered-feature queries, and the regional browser test requires visible grid features after fitting. Both the regional test and the existing source-23 navigation/regression suite pass at 320 and 1280 pixels, with zero external requests. Run the latter with BASE_URL set to the isolated server. The build and whitespace check pass.

## Retained solar wind and bulletin guidance

The guidance endpoint is GET /api/extensions/v1/m4_aurora/guidance with required offset-aware cutoff and target query parameters. #521 and #522 can use products.mag, products.wind, products.threeDay and products.outlook. Products include status, reason, receipt, digest and expiry. Bulletin products add native issued time, bins with UTC start/end and Kp, and selected containing the target bin or null. Outlook also retains radioFlux in sfu and aIndex. Three-day bins retain NOAA storm scale labels. Partition keys are never presented as forecast validity.

Pairs contain UTC, active source, magnetic and wind values with native flags and age at target. Matching requires the exact source and instant. Missing numbers stay null. At most 240 newest pairs are returned, with total pairCount and unpairedCount. The API has no fetch path. Cache integrity and retention are checked through the read-only cache reader, and receipt must precede cutoff. Future cutoffs are rejected. Product issue times must precede cutoff.

The four root-retained payloads total 4,666,800 bytes across four GETs at USD 0. Local reads confirmed 1,417 paired active measurements, 24 three-hour Kp bins and 27 daily outlook bins. The wind record at 09:32 UTC has two active SOLAR1 entries with conflicting missing/populated fields. Both are excluded, with duplicateKeysExcluded reported. No raw provider payload is committed.

The panel provides cutoff/target controls, dated bulletin tables, selected Kp and a timestamp selector for paired measurements with units, flags and ages. It keeps local visibility unknown. Provider attribution is NOAA/NWS Space Weather Prediction Center under the previously reviewed public-use terms. No new acquisition was performed.

Ten unit tests, the build, and three browser scripts pass. Run guidance.mjs, real.mjs and ../ui/source-23/check.mjs from the corresponding e2e directories with BASE_URL for the local server. Guidance checks exercise real retained values, keyboard selection, an earlier cutoff that hides all four records, 320/1280 layouts and zero external requests. Required sources outside these four products remain open. Handoff to #521, #522, #474 and #475.

Review checks now reject discontinuous or duplicate dates and incorrect three-hour ends. Date parsing accepts repeated spaces. The outlook is labelled largest daily Kp, separately from three-hour Kp. Twelve unit tests pass, and the real browser test opens both bulletin tables and paired measurement values at both widths.
