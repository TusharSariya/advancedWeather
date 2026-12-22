# Retained MODIS snow context

Refs #546. Open MODIS snow cover from the source catalogue. The view displays Terra MOD10A1 collection 061 NDSI snow index, native pixels, retrieval quality, algorithm flags, classes and geographic corners. Select the town and acquisition day independently of the forecast clock. The keyboard pixel selector exposes the same values as the grid. Blue through white represents eligible index values, and grey represents unknown or excluded retrievals.

The retained examples include eligible centre snow at St. John’s on March 9, 2025 and Whitbourne on March 16, 2026. QA 0 and 1 qualify. QA 2 remains visible with its lower eligibility status. Cloudy August centres display unknown. Receipt, observation age, expiry, attribution and digest accompany the values. MOD10A1’s index cannot supply snow depth or fractional cover.

The separate lighting button reads a January 1, 2026 north sector at the same town. Dates and missing spatial correspondence remain explicit. No qualified snow and radiance pair was found among the retained common days. The exact paired-observation acceptance remains open. No brightness correction is applied.

Build, eight repository tests and real Chrome checks at 320 and 1280 pass. The browser compares both eligible centres to the local API, inspects pixels with the keyboard, reads separate radiance, switches to cloud and injects a delayed failure. Missing data clears the grid. Forecast selection survives and external requests remain zero.

Run the standard local launcher with the retained cache and #471 backend, then run `BASE_URL=http://127.0.0.1:49546 node poc/map/e2e/m4/ui/source-49/check.mjs`. Also run `npm run build --prefix poc/map/web`, `python3 -B -m unittest discover -s tests` and `git diff --check`.

This UI made no provider requests, production writes or additional expenditure. Shared navigation belongs to #474 and combined release checks to #475.

Review correction clears the sector before each read, cancels superseded requests and catches malformed or failed responses. The view checks returned site, daily product, requested day, bearing, native units, expiry and finite or null mean. Delayed HTTP failure and mismatched-site browser cases pass at both widths. Pairing remains open.
