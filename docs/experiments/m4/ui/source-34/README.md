# VIIRS monthly and annual composites

Refs #531. Open EOG VIIRS from the source catalogue to inspect retained monthly and annual radiance. Select either town, a product and a period. The requested bearing and its opposite show sector means, distance bands, eligible counts and an inspectable native grid. Each cell retains radiance, eligibility and coverage. Missing values stay unknown. The forecast clock leaves composite periods unchanged.

The view uses the local #471 sector API and the #404 retained evidence. Product names, units, receipt, expiry, digest and limitations accompany each sector. The colours use each grid's range, with negative radiance assigned the lowest colour and excluded cells grey. Building clearance and ground sky brightness remain unknown.

Production build and eight repository tests pass. Real browser verification passed against the #471 endpoint at 320 and 1280 pixels for both towns and both product types. The selected native cell and sector summary match the retained response. Some periods have no eligible sector pixels and remain unknown. Run BASE_URL with the local server and node poc/map/e2e/m4/ui/source-34/check.mjs. The check covers both towns, monthly and annual products, native cells, keyboard selection, forecast stability, failure clearing and external traffic at 320 and 1280 pixels.

This worker made no provider requests or production writes and spent $0. Shared navigation belongs to #474 and release checks to #475.
