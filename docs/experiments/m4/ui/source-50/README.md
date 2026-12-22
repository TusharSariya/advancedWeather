# Routing source UI

Issue #547, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, OpenStreetMap and OSRM, Open source view. Choose home, leave now or delayed departure, edit setup minutes and return deadline, then inspect readiness. The forecast clock remains visible. Invalid inputs clear prior detail.

The [routing review](../../../source-osm-osrm/README.md) and [route integration](../../routes/README.md) retain synthetic experiments only. No qualified real route or geometry contract exists. Geometry, endpoint legality, travel duration, readiness and return slack therefore remain unknown. No fictional travel duration is substituted into the source view.

Build and Chrome checks passed at 320 and 1280 pixels, covering catalogue navigation, changed setup, keyboard activation, invalid setup/deadline, preserved forecast, cleanup and zero external requests. Run npm run build --prefix poc/map/web, launch the local app on port 49547 and run node poc/map/e2e/m4/ui/source-50/check.mjs. BASE_URL supports another local server.

Keep native route comparisons, legal endpoint, disconnected geometry and missing-return validation open. Hand off shared navigation to #474 and combined release checks to #475. No acquisition, graph deployment or cost introduced.
