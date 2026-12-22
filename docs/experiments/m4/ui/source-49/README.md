# MODIS snow UI

Issue #546, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, MODIS snow cover, Open source view. Choose a town, UTC acquisition day and product edition. Inspection keeps the acquisition request separate from the shared forecast clock and explains missing snow and radiance evidence.

The [retained source review](../../../source-snow/README.md) contains synthetic sidecar parsing only. No qualified native granule or numerical UI interface is available. Snow fraction, masks, QA, footprint, receipt and matching radiance remain unknown. The snow layer stays disabled. Real cell verification and radiance pairing remain open.

Production build and Chrome checks passed at 320 and 1280 pixels. Tests cover catalogue navigation, keyboard activation, missing date, edition switching, shared site selection, disabled retrieval, cleanup, overflow and zero external requests.

Run npm run build --prefix poc/map/web, launch the local app on port 49546, then node poc/map/e2e/m4/ui/source-49/check.mjs. BASE_URL can select another local server.

Hand off shared Lighting navigation to #474 and combined release checks to #475. No provider calls, collection, deployment or spending.
