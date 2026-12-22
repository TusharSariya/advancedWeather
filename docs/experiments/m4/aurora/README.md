# Aurora evidence - issue 468

2026-12-22. Local implementation, no real capture yet. No observing success percentages or forecast-skill claims. M3 total-cloud values are unchanged; no common real aurora/cloud validity hour was established.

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

Tests cover past readiness for each method, all missing rows, malformed local input and browser keyboard controls with a clearly synthetic API response. These do not satisfy the required real-sample age measurement. Real cache reuse, receipt age and retained sample rerun remain blocked pending root capture. No cloud dependency or Python package installation is needed for these standard-library unit tests. Full API runtime integration remains to be verified by orchestration.
