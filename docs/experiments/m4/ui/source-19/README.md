# Shadow geometry reference UI

Issue #516, parent #455. Checked December 22, 2026. Incremental spend $0.

Open Source catalogue, Inspect local catalogue, NASA shadow geometry explanation, Open source view. Select Path edge, Observer elevation or Lunar limb. The text explains which missing assumptions prevent local precision claims. The NASA link matches the [retained source review](../../../source-eclipse/README.md). The panel reports the shared site and forecast reference hour separately from unknown eclipse contacts.

The production build and offline Chrome checks at 320 and 1280 pixels passed. Checks cover catalogue navigation, keyboard selection, absent reference handling, unchanged forecast slider, narrow layout and cleanup. Zero external requests occurred. The missing-reference check injects an unknown selection to verify the fallback. External page availability was not rechecked because this assignment permits no provider reads.

Run npm run build --prefix poc/map/web, start the local launcher on port 49516, then run node poc/map/e2e/m4/ui/source-19/check.mjs. BASE_URL can select another local server.

No numeric geometry contract or contact times are retained. The path-edge example is explanatory text, with no measured footprint or claimed precision. Real contacts and combined event navigation remain open for #474 and #475. No provider acquisition or deployment occurred.
