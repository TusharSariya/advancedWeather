# Marine buoy inspector

Issue #537, parent #455. Checked December 22, 2026. Incremental cost $0.

Open Source catalogue, Inspect local catalogue, ECCC marine buoys, Open source view. Select a comparison town and wind, air temperature or sea temperature to inspect the corresponding measurement requirements. The active map forecast remains separate from unavailable buoy validity.

The [source review](../../../source-buoys/README.md) contains synthetic reader tests only. No qualified native buoy report or numerical UI contract is retained. Position, measured wind, temperature, QC, sensor metadata, seasonal availability and receipt remain unknown. No marker or measured chart is fabricated.

Production build and offline Chrome checks passed at 320 and 1280 pixels. Checks cover catalogue navigation, keyboard focus, changing measurements, missing sea temperature, disabled observation controls, cleanup, retained clock, no overflow and zero external requests.

Run npm run build --prefix poc/map/web, launch the local app on port 49537, then run node poc/map/e2e/m4/ui/source-40/check.mjs. BASE_URL can select another local server.

Keep real wind/position reconciliation, drift and seasonal outage replay open pending qualified reports. Hand off shared navigation to #474 and combined release validation to #475. No new acquisition, backend changes or deployment.
