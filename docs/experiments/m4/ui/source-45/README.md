# Satellite element UI

Issue #542, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, CelesTrak GP, Open source view. Enter a complete catalogue identifier and exposure duration, choose either town and inspect pass readiness. The retained forecast hour appears in UTC and America/St_Johns. Invalid identifiers and exposures clear the requested result.

The [source review](../../../source-celestrak/README.md) provides synthetic element experiments only. No qualified element set or validated propagation interface is retained. Epoch, age, propagation window, precise tracks and exposure intersection stay unavailable. Keep the real pass and stale-element checks open pending qualified inputs.

Production build and Chrome checks passed at 320 and 1280 pixels. Checks cover catalogue navigation, keyboard inspection, full identifiers, invalid exposure and identifier, missing elements, shared town selection, cleanup, overflow and zero external requests.

Run npm run build --prefix poc/map/web and node poc/map/e2e/m4/ui/source-45/check.mjs with the local launcher on port 49542. BASE_URL selects another local server.

Hand off shared Sky navigation to #474 and combined release verification to #475. No provider acquisition, spending or deployment.
