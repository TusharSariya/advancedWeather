# Occultation prediction UI

Issue #541, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, International Occultation Timing Association, Open source view. Select either town and inspect path, timing or revision requirements. The forecast reference remains independent of unavailable event timing.

The [retained source review](../../../source-occult/README.md) contains synthetic research examples only. No qualified real prediction or numerical interface is available. Native points, uncertainty corridors, timing across midnight and outdated prediction verification remain open.

Production build and Chrome checks passed at 320 and 1280 pixels. Checks cover catalogue navigation, keyboard focus, site selection, missing prediction, disabled path, cleanup, overflow and zero external requests.

Run npm run build --prefix poc/map/web and node poc/map/e2e/m4/ui/source-44/check.mjs with the local launcher on port 49541. BASE_URL selects another local server.

Hand off shared Sky navigation to #474 and integrated verification to #475. No provider calls, private records or spending.
