# Retained solar wind measurements

Issue #521, parent #455. Checked 2026-12-22. Source catalogue → Inspect local catalogue → NOAA real-time solar wind → Open source view opens the retained series.

The panel plots speed, density, total field and signed GSM Bz from the existing guidance endpoint. Its 240 latest paired measurements preserve source and time, original receipt, digest and native quality flags. Select a timestamp to inspect its actual value and lag to setup. No propagation or aurora visibility is inferred. Local times use America/St_Johns.

The trace excludes missing flags, nonzero quality flags, null measurements and values older than an explicitly labelled 60-minute application display limit. Gaps over two minutes and source changes disconnect segments. Historical values remain inspectable with their withheld state. This conservative display rule is not a provider forecast horizon.

Build and browser checks passed at 320 and 1280 pixels. Checks use the retained API, signed Bz, plotted values, keyboard timestamp selection, stale setup, delayed failure, cleanup and zero external requests. Run npm run build --prefix poc/map/web and node poc/map/e2e/m4/ui/source-24/check.mjs with BASE_URL for the local server.

No acquisition, ledger changes or spending occurred. The API exposes at most 240 pairs. Full history, independent quality interpretation and propagation are outside this view. Hand off navigation and combined release checks to #474 and #475.
