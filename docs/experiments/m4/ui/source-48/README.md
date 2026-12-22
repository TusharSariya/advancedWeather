# WorldCover land class UI

Issue #545, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, ESA WorldCover, Open source view. Choose edition, town and clockwise true-north bearing. A terrain link provides the next view. The map forecast remains available.

The [retained source review](../../../source-worldcover/README.md) has synthetic pixel research and proposed download contracts only. No qualified native tile or numerical UI contract exists. The overlay stays disabled. Native class, pixel footprint, boundary crossing, quality and receipt checks remain open. Classification guidance preserves edition differences and unknown masks.

Production build and Chrome checks passed at 320 and 1280 pixels. Checks cover catalogue navigation, edition and town selection, keyboard bearing endpoints, unavailable tile, cleanup, overflow and zero external requests.

Run npm run build --prefix poc/map/web, start the local launcher on port 49545 and run node poc/map/e2e/m4/ui/source-48/check.mjs. BASE_URL can target another loopback server.

Hand off shared Site navigation to #474 and release verification to #475. No provider requests, acquisition or private collection.
