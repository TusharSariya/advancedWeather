# Eclipse source UI

Issue #515, parent #455. Verified December 22, 2026. Open Source catalogue, Inspect local catalogue, NASA eclipse catalogs and limb guidance, then Open source view.

The panel inspects the documented April 2024 SVS reference, chosen town and requested contact type. Missing events and all missing local contacts remain explicit. The map forecast clock stays separate. Path rendering remains disabled until eligible geometry and metadata exist.

The [source review](../../../source-eclipse/README.md) contains no native archive, verified path identifier or local contact. No positive numerical contract is available to wire into this component. Site membership, catalogue edition, CRS, clock conversion, limb corrections and contact accuracy remain unverified. Neither synthetic polygons nor central-line contacts supply these gaps.

Production build and Chrome checks passed at 320 and 1280 pixels. Catalogue navigation, town and contact changes, keyboard return, absent event, retained forecast controls, overflow and cleanup were checked with zero external requests. No provider reads, spending or deployment occurred.

Run npm run build --prefix poc/map/web and node poc/map/e2e/m4/ui/source-18/check.mjs with the local launcher on port 49515. BASE_URL can target another local test server.

Hand off to #474 for shared navigation and #475 for combined release checks. Keep the real path and contact acceptance checks open.
