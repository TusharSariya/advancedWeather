# GOES night input inspector

Issue #505, part of #455. The source catalogue entry for GOES nighttime products opens an inspector for three retained GOES-19 scans. Select the diagnostic and scan, then inspect actual C13 brightness temperature, categorical cloud mask and cloud top height with DQF, acquisition interval, source and receipt. Local times use America/St_Johns. The sample is near St. John’s. Whitbourne coverage remains unavailable.

Night microphysics stays unavailable because the matched recipe channels and scaling are absent. Optical depth stays unavailable because no eligible native retrieval or applicability mask is retained. The display never turns high cloud into ground fog or a clear lower layer. Real diagnostic and optical-depth acceptance remain open.

Verified December 22, 2026. The production build and Chrome checks at 320 and 1280 pixels pass. Tests use catalogue navigation, keyboard inspection, all three scan options, diagnostic selection and an expired-response fixture. The successful C13 value comes from the retained native API. External requests and incremental spend are zero. Run npm run build --prefix poc/map/web and node poc/map/e2e/m4/ui/source-08/check.mjs with BASE_URL pointing to the local server.

The inspector rechecks local retention on each read and removes prior results before reading. #466 supplies the native interface. #474 owns combined navigation and #475 owns release evidence. Keep #505 open for the missing channel recipe and optical-depth retrieval.
