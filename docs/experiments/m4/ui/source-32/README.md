# Buildings source view

Issue #529, parent #455. Checked 2026-12-22 with USD 0 incremental spend.

Open Source catalogue, Inspect local catalogue, Overture buildings, Open source view. Select either town and adjust the requested bearing. The view links to the terrain bearing profile and preserves the map forecast. No footprint, height or clear-horizon claim is produced from absent evidence.

The [source contract](../../../source-buildings/README.md) has research and fictional parser examples only. No qualified building extract or numerical footprint interface is available. Real polygon selection, bearing intersection and native height reconciliation remain open. Missing height, part coverage and provenance are explicitly unknown.

Production build and Chrome checks passed at 320 and 1280 pixels. Tests cover catalogue navigation, keyboard bearing endpoints, town selection, missing geometry, disabled outlines, cleanup, overflow and zero external requests. Reproduce with npm run build --prefix poc/map/web, the standard local launcher on port 49529, then node poc/map/e2e/m4/ui/source-32/check.mjs. BASE_URL can select another local instance.

Hand off shared Site navigation to #474 and release verification to #475. No provider calls, deployment or private collection.
