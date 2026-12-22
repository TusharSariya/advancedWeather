# CME arrival outlook UI

Issue #543, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, NASA CCMC DONKI and CME Scoreboard, Open source view. Choose event analyses, simulations or community predictions and enter a trip interval. UTC inputs display America/St_Johns context alongside the unchanged map forecast.

The [source review](../../../source-donki/README.md) contains documentation and synthetic examples. No qualified native event payload or numerical arrival interface exists. Event identity, individual arrival predictions, spread and revision history remain unavailable. The panel explains the required receipts and separate model estimates without presenting invented values.

Production build and Chrome checks passed at 320 and 1280 pixels. Tests cover catalogue navigation, keyboard activation, missing arrival evidence, invalid intervals, product changes, cleanup, overflow and zero external requests.

Run npm run build --prefix poc/map/web and node poc/map/e2e/m4/ui/source-46/check.mjs using the local launcher on port 49543. BASE_URL can select another local server.

Keep real two-estimate comparison and historical revision isolation open. Hand off shared navigation to #474 and release verification to #475. No acquisition, deployment or private records.
