# Historical OMNI inspector

Issue #524, parent #455. Checked 2026-12-22. Open Source catalogue, Inspect local catalogue, NASA OMNIWeb, Open source view.

The inspector selects HRO one-minute, HRO five-minute or hourly LRO context and a UTC interval. HRO bow-shock timing and the risk of double propagation shifting are visible. Interval summaries display America/St_Johns time. Historical controls preserve the real map forecast hour.

The [retained source review](../../../source-omni/README.md) has synthetic reader examples and proposed contracts only. No qualified native series or numerical API exists. Bz, flags, units, receipt, version and lag remain unavailable. Real timestamp comparison, fill masking and original-availability checks remain open. The view cannot feed historical revisions into forecasts.

Build and Chrome checks passed at 320 and 1280 pixels, including catalogue navigation, keyboard inspection, resolution changes, reversed intervals, forecast preservation, overflow, cleanup and zero external requests. Run npm run build --prefix poc/map/web, start the normal launcher on port 49524, then node poc/map/e2e/m4/ui/source-27/check.mjs. BASE_URL selects another local server.

Handoff to #474 for shared navigation and #475 for release verification. No provider calls, collection or spending. Incremental cost $0.
