# Ferry crossing UI

Issue #533, parent #455. Checked 2026-12-22 with $0 incremental spend.

Open Source catalogue, Inspect local catalogue, Provincial ferries, Open source view. Select whether the itinerary requires a crossing and enter departure and return deadline in UTC. The inspector displays the requested local interval and withholds round-trip confirmation when sailing evidence is absent.

The [source review](../../../source-ferries/README.md) supplies synthetic research examples only. No qualified timetable, terminal record or operational sailing interface is retained. Terminal pair, check-in, next crossing, service change and return remain unavailable. The two illustrative towns do not establish a ferry requirement.

Production build and offline Chrome checks passed at 320 and 1280 pixels. Catalogue navigation, keyboard activation, missing sailings, invalid deadline, local time display, cleanup and overflow checks passed with zero external requests.

Run npm run build --prefix poc/map/web and node poc/map/e2e/m4/ui/source-36/check.mjs using the local launcher on port 49533. BASE_URL can select another local instance.

Keep the real crossing and cancellation acceptance checks open. Hand off shared route timeline navigation to #474 and release verification to #475. No acquisition, deployment or private inputs were introduced.
