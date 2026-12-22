# Regional terrain UI

Issue #528, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Source catalogue → Inspect local catalogue → NRCan MRDEM → Open source view. Select either town and regional elevation, sector horizon or high-resolution transition. The view explains the required local cell evidence and links to retained terrain coverage. The forecast and shared site remain available.

The [MRDEM source review](../../../source-mrdem/README.md) documents 30 m support and CGVD2013, but the [terrain integration](../../terrain/README.md) has no qualified MRDEM subset. No numerical interface exists locally. Elevation, footprint, profile and uncertainty stay unavailable. Real sample, void, datum and transition checks remain open until native inputs are qualified. No synthetic elevation replaces those inputs.

Production build and offline Chrome checks passed at 320 and 1280 pixels for catalogue navigation, shared site controls, keyboard comparison changes, missing coverage, disabled layer, cleanup and overflow. External requests were zero. Run npm run build --prefix poc/map/web, start the local launcher on port 49528, then node poc/map/e2e/m4/ui/source-31/check.mjs. Set BASE_URL for another local server.

Handoff to #474 for shared navigation and #475 for combined validation. Keep #528 open for real regional terrain evidence.
