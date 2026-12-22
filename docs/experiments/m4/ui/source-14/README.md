# IGRA upper air UI

Issue #511, parent #455. Checked 2026-12-22 with USD 0 incremental cost.

Open Source catalogue → Inspect local catalogue → IGRA radiosondes → Open source view. Choose observer site, temperature/humidity/wind and pressure/geopotential height. The selected map forecast remains visible with UTC and America/St_Johns time. Station and launch controls are disabled because the [retained observation evidence](../../observations/README.md) has no permitted sounding or inventory. Every profile selection reports its missing levels and provenance. No invented station or profile is plotted.

The [source review](../../../source-igra/README.md) documents unverified native parsing, delivery latency and station coverage. Distance, launch validity, receipt, age and uncertainty remain unknown. No local positive sounding contract exists to populate the chart. Two native levels, launch switching, missing-level gaps and real sounding replay remain open. Remote profiles cannot establish local surface visibility or marine fog.

Verification used `npm ci --offline --prefix poc/map/web --no-audit --no-fund`, `npm run build --prefix poc/map/web`, the standard local launcher on port 49511, and `node poc/map/e2e/m4/ui/source-14/check.mjs`. Build passed. Chrome at 320 and 1280 pixels passed actual catalogue navigation, missing launch states, changed field/axis/site, keyboard detail expansion, no horizontal overflow, cleanup and zero external requests. The test supports BASE_URL for integrated replay. No provider calls, new data or spending occurred. Relative links and `git diff --check` passed.

Hand off catalogue and map navigation to #474 and integrated release verification to #475. Keep the real sounding checks and source acquisition under #465 open. This UI presents source readiness and does not establish forecast skill.
