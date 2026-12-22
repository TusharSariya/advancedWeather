# Solar wind UI

Issue #521, parent #455. Checked 2026-12-22 with USD 0 incremental spend.

Open Source catalogue, Inspect local catalogue, NOAA real-time solar wind, Open source view. Select speed, density, field strength or signed Bz and a setup instant. The panel explains required units and frame, keeps the forecast reference separate, and reports unknown measurement age and propagation lag.

The retained source contract has no qualified solar-wind pair. The existing aurora endpoint only supplies a readiness row for this source. A real series, measured speed/Bz comparison and telemetry-gap rendering remain open pending native samples and a numerical interface. No inferred arrival or aurora sighting is displayed.

Production build and Chrome checks at 320 and 1280 pixels passed, covering catalogue navigation, keyboard activation, invalid setup time, missing samples, overflow, cleanup and zero external requests. Run npm run build --prefix poc/map/web and, with the local server on port 49521, node poc/map/e2e/m4/ui/source-24/check.mjs. BASE_URL supports another local port.

Hand off shared Aurora navigation to #474 and combined release checks to #475. No provider collection, private records or backend changes.

The browser check waits for the real forecast before opening the catalogue and activates the source summary by keyboard to avoid initial map layout movement. Three consecutive runs passed at both widths after this correction.
