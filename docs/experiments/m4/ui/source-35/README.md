# NL511 road evidence UI

Issue #532, parent #455. Checked 2026-12-22 with USD 0 incremental spend.

Open Source catalogue, Inspect local catalogue, NL511, Open source view. Choose outbound or return and a UTC interval. Inspection displays UTC and America/St_Johns bounds and explains why route restrictions remain unknown. Changing the leg or interval clears the prior inspection. The official advisory link is available for deliberate human navigation.

The [retained source review](../../../source-nl511/README.md) contains synthetic examples and a proposed Events contract. No qualified real event feed, route geometry or numerical local interface is retained. No restriction, safe passage or reopening is inferred. Real segment matching, expiry and outbound/return verification remain open.

Production build and Chrome checks passed at 320 and 1280 pixels, including catalogue navigation, keyboard activation, invalid intervals, leg switching, cleanup, overflow and zero external requests. Run `npm run build --prefix poc/map/web`, start the local launcher on port 49532 and run `node poc/map/e2e/m4/ui/source-35/check.mjs`. `BASE_URL` can select another local server. The build retains the existing bundle size warning.

Hand off shared Trip navigation to #474 and release checks to #475. No provider acquisition, spending or deployment. API permissions, fees and retained receipt evidence remain source prerequisites.
