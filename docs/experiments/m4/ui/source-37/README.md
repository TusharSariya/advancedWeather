# Park access UI

Issue #534, parent #455. Verified December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, Parks Canada, Open source view. Select a documented Terra Nova viewing candidate and enter arrival and exit in UTC. The inspector displays the requested local interval and keeps access unresolved through return.

The [retained source review](../../../source-parks/README.md) provides viewing descriptions and limits of facility hours. No qualified hours or closure records or numerical API are retained. Night entry, parking, seasonal restrictions and gates remain unknown. Real exit-after-closing validation remains open. No permission follows from designation.

Production build and Chrome checks passed at 320 and 1280 pixels. Checks cover catalogue navigation, keyboard activation, invalid intervals, a visit crossing midnight, unknown access, forecast preservation, cleanup and zero external requests.

Run npm run build --prefix poc/map/web, launch the standard local server on port 49534, then node poc/map/e2e/m4/ui/source-37/check.mjs. BASE_URL can target another local server.

Hand off shared navigation to #474 and combined release verification to #475. No collection, provider requests or deployment.
