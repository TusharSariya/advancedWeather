# STJ observatory UI

Issue #523, parent #455. Checked December 22, 2026. Incremental cost $0.

Open Source catalogue, Inspect local catalogue, NRCan St. John's observatory, Open source view. Choose the town and observed, review or forecast role. Locate STJ metadata centres the map on the documented observatory position. The marker focuses the series control. Approximate great-circle distances use public town anchors and the documented station coordinate from the [source review](../../../source-stj/README.md).

No qualified magnetic payload or numerical UI contract is retained. Component values, native units, cadence, calibration, receipt, quality and age remain unknown. No trace is rendered. Real value reconciliation and outage replay remain open. The map forecast time is labelled independently.

Production build and Chrome at 320 and 1280 pixels passed catalogue navigation, town and role selection, missing series, marker keyboard focus, cleanup, no overflow and zero external requests. Run npm run build --prefix poc/map/web and BASE_URL=http://127.0.0.1:49523 node poc/map/e2e/m4/ui/source-26/check.mjs with the local launcher running.

Hand off shared Aurora navigation to #474 and integrated release checks to #475. No acquisition, deployment or private inputs.
