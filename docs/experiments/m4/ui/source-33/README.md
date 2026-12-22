# Black Marble daily radiance

Refs #530. The source catalogue opens Black Marble daily radiance. Choose a town, observation date and bearing. The north-up 49 × 49 native grid shows eligible radiance and excluded pixels separately. The keyboard cell selector exposes native radiance, retrieval age, QC, cloud mask, snow flag and gap-filled estimate. Sector means and four distance bands use the retained lighting API.

The daily record keeps its own UTC date while the forecast clock remains unchanged. Missing or expired records clear values. Gap-filled estimates remain separate from the eligible measured sector. Satellite radiance cannot establish ground sky brightness or local glare.

Production build and eight repository tests pass. Real browser acceptance passed against the completed lighting API at 320 and 1280 pixels. Both towns, January 2025 and January 2026, bearings 0 and 359 degrees, actual radiance and QC values, sector means and missing-response clearing passed. Some sectors have zero eligible cells and retain an unknown mean. Run the local server with its qualified cache and set BASE_URL for node poc/map/e2e/m4/ui/source-33/check.mjs. The check requires both towns at two dates and two bearings, compares cells and sector means, and exercises keyboard selection and delayed failures at 320/1280 pixels while blocking outside traffic.

No provider requests, production writes or spending occurred. Handoff to #474 and #475 for shared navigation and release evidence.
