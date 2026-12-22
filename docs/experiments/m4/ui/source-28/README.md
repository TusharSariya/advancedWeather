# SRS camera coverage UI

Issue #525, parent #455. Verified December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, University of Calgary SRS, Open source view. Choose either town and inspect calibration, cloud contamination or image rights requirements. The map forecast remains visible with its independent UTC and local reference time.

The [retained source review](../../../source-srs/README.md) has no eligible observatory inventory, native image or calibration. Station selection is disabled, directional coverage and outcomes are unknown, and no image requests occur. No qualified positive numerical interface exists. Keep real coverage, calibration-period and town comparison checks open.

Production build and Chrome checks passed at 320 and 1280 pixels. The browser test checks catalogue entry, missing coverage, condition selection, keyboard focus, overflow, forecast preservation, cleanup and zero external requests. Run npm run build --prefix poc/map/web, start the local launcher on port 49525, then node poc/map/e2e/m4/ui/source-28/check.mjs. BASE_URL can target another local launcher.

Hand off shared navigation to #474 and combined release verification to #475. No new collection, backend changes or provider costs.
