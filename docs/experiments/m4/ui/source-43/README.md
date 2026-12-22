# Gaia reference star UI

Issue #540, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, ESA Gaia DR3, Open source view. Enter a source identifier, requested Julian epoch and photometric band. Identifiers remain decimal text, preserving digits beyond JavaScript integer precision. Invalid identifiers and epochs show an actionable message. Changed inputs clear the previous result.

The [Gaia source review](../../../source-gaia/README.md) contains synthetic parser examples only. No qualified native star or numerical UI interface is retained. Positions, proper motion, photometry, receipt and uncertainty remain unavailable. The panel explains the evidence needed before propagation or camera calibration. Real star comparison and epoch propagation acceptance checks remain open.

Production build and Chrome checks passed at 320 and 1280 pixels. Tests cover actual catalogue entry, keyboard activation, a long identifier, epoch and band changes, invalid inputs, missing evidence, overflow and cleanup. Zero external browser requests occurred.

Run npm run build --prefix poc/map/web and node poc/map/e2e/m4/ui/source-43/check.mjs with the local launcher on port 49540. BASE_URL may point to another local server. Hand off shared Sky navigation to #474 and combined release checks to #475. No provider collection, backend changes or deployment.
