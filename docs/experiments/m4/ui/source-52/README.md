# Road camera coverage UI

Issue #549, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, Provincial highway cameras, Open source view. Select outbound or return and inspect location, frame age or permission requirements. The selected forecast remains visible. No camera images, coordinates or identifiers are loaded or persisted.

The [source review](../../../source-road-cameras/README.md) contains synthetic metadata research only. No qualified native metadata or numerical UI interface is retained. Camera locations, direction, receipt, frame time, age and viewing coverage remain unknown. The map control stays disabled. Independent frame timing and permitted metadata are required before plotting or freshness claims.

Production build and offline Chrome checks at 320 and 1280 pixels passed catalogue navigation, keyboard focus, requirement selection, missing metadata, absent image elements, cleanup and zero external requests. Run npm run build --prefix poc/map/web and node poc/map/e2e/m4/ui/source-52/check.mjs with the standard launcher on port 49549. BASE_URL may select another local server.

Keep real camera-record reconciliation, stale metadata and offline feed verification open. Hand off shared Trip navigation to #474 and combined release verification to #475. No acquisition, deployment or private collection.
