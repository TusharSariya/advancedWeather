# Community report UI

Issue #526, parent #455. Checked 2026-12-22 with $0 incremental cost.

Open Source catalogue, Inspect local catalogue, Aurorasaurus, Open source view. Select the requested previous one, three or six hour interval. UTC and America/St_Johns interval bounds follow the retained forecast clock.

The [source review](../../../source-aurorasaurus/README.md) contains no qualified permitted aggregates or operational numerical interface. Positive, negative and total counts remain unknown. The layer stays disabled. The view explains reporting bias and the requirements for coarse regions and dated provenance. No locations or contributor identifiers are read or retained.

Production build and Chrome checks passed at 320 and 1280 pixels. Checks cover actual catalogue navigation, keyboard focus and selection, unknown counts, disabled layer, cleanup, overflow and zero external requests. Run npm run build --prefix poc/map/web, start the local launcher on port 49526, then run node poc/map/e2e/m4/ui/source-29/check.mjs. BASE_URL can select another local instance.

Keep real aggregation and source-count reconciliation open. Hand off shared navigation to #474 and release verification to #475. No provider requests, public report collection or privacy claims about untested provider records were introduced.
