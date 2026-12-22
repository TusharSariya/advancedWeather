# Historical community report UI

Issue #544, parent #455. Checked December 22, 2026 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, Aurorasaurus historical CSV, Open source view. Enter a historical UTC interval and inspect its local-time equivalent and evidence requirements. Unknown counts remain separate from zero and explicit negative reports.

The [retained source review](../../../source-aurorasaurus/README.md) contains synthetic parser examples only. No qualified aggregate or numerical archive interface exists. Archive edition, licensed coverage, receipt and counts remain unavailable. No reporter identities, precise locations or raw reports are accepted or displayed.

Production build and Chrome checks passed at 320 and 1280 pixels. Checks cover catalogue navigation, keyboard inspection, reversed intervals, missing aggregate, forecast preservation, cleanup, overflow and zero external requests.

Run npm run build --prefix poc/map/web and node poc/map/e2e/m4/ui/source-47/check.mjs with the local launcher on port 49544. BASE_URL selects another loopback server.

Keep real aggregate counts, de-duplication and suppression validation open. Hand off shared navigation to #474 and combined release checks to #475. No collection, deployment or spending.
