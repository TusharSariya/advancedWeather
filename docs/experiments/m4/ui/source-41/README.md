# ERA5 historical climate UI

Issue #538, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, ERA5 reanalysis, Open source view. Choose an individual historical hour or monthly baseline, edit its period and inspect the requirements. UTC requests display America/St_Johns time. The real forecast clock remains unchanged.

The [retained review](../../../source-era5/README.md) contains synthetic parser evidence and proposed contracts. No qualified ERA5 hour, baseline or numerical interface exists. Native values, units, level, grid, resolution, sample counts and edition remain unverified. There is no enabled layer or cross-statistic difference. Historical availability and real value reconciliation remain open.

Production build and Chrome tests at 320 and 1280 pixels passed catalogue navigation, keyboard activation, hourly and baseline gaps, reversed baseline years, forecast preservation, overflow and cleanup. External requests were blocked and counted at zero.

Run npm run build --prefix poc/map/web, launch the local app on port 49538 and run node poc/map/e2e/m4/ui/source-41/check.mjs. BASE_URL can select another local server. Hand off to #474 for shared navigation and #475 for release verification. No acquisition, backend changes or deployment.

## Retained source integration

The source view now reads the retained ERA5 history API. Individual hours show
both town anchors and native cloud cells. The same-hour example baseline shows
its actual dates and sample counts. Its ten-year definition covers December 23
at 01 UTC during 2016–2025. Monthly climatology remains unavailable. Historical
controls preserve the active forecast hour.

At 320 and 1280 pixels the real retained readings, baseline, keyboard controls,
missing hour, unavailable API, catalogue return and overflow checks pass with
zero external requests. Eight repository tests and the production build pass.
Use the existing browser command above. No provider calls, new data collection
or spending occurred. Native cell masks remain unknown, and operational forecast
differences are withheld. Hand off combined navigation to #474 and #475.
