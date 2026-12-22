# Persistent forecast geography

Issue #551. Opening an M4 evidence panel now retains the mounted provider layer and a compact provider clock. Forecast returns to the full readout. Back to explorer explicitly restores the simulation. The source catalogue links installed public views, including detailed source views kept out of the main dropdown. Private inventory rows 15, 38 and 53 have no navigation link.

The implementation retains the same canvas and its map listeners, source selection and provider clock instance. Existing source components continue to own their content. A shared source detail helper supports consistent unavailable states and return navigation. Offline mode retains the existing explicit tile-disabled status and attribution.

Run the loopback server on port 49551 with the existing permitted cache and locked dependencies. Then run the following from the repository root.

```sh
node poc/map/e2e/m4/ui/source-54/check.mjs
npm run build --prefix poc/map/web
git diff --check
```

The browser check accepts BASE_URL for another loopback port. At 320 and 1280 pixels it verifies the 21:30 NST HRDPS frame, persistent canvas and clock, catalogue navigation, return to Forecast, deliberate simulation exit, absence of horizontal overflow and zero external requests. The production build and whitespace checks pass.

No provider acquisition, cache mutation or spending. Real forecast values come from the previously retained HRDPS package. No live basemap request was tested. Renderer failure handling remains the existing forecast behavior and has not been independently re-exercised by this focused browser check. Full #474 integration and #475 release checks remain downstream.

## Catalogue registration correction

The catalogue now observes the panel selector while mounted. It updates only source buttons when an installed panel appears or disappears, preserving expanded entries and the search text. Search entered before inspection applies to the returned entries. The observer disconnects during panel cleanup. Rows 15, 38 and 53 remain excluded even if a matching option is present.

The existing browser script now removes the HRDPS option before inspection, restores it afterward, removes and restores it a second time, and checks link availability each time. It also checks pre-inspection filtering, preserved expansion and private exclusions with injected options. Both 320 and 1280 px checks pass using the real retained forecast and zero external requests. Production build and whitespace checks pass. This correction does not add data acquisition or change forecast selection.

## Local style failure verification

December 22, 2026 follow-up replaces the earlier untested style-failure limitation.
Run `node poc/map/e2e/m4/ui/source-54/failure.mjs` with BASE_URL pointing to the
local server. The browser substitutes a 503 response for the local test style.
At both 320 and 1280 pixels the map becomes unavailable after exactly one style
attempt. The selected HRDPS hour and 98.975% readout survive catalogue, station
and weather-panel navigation. The unavailable canvas is withheld. Returning to
Forecast retains the real source and value. All three geography attribution links
remain present. No external request or horizontal overflow occurs.

The existing catalogue and forecast persistence suite also passes at both widths.
No application change was needed. This checks a controlled local style failure.
It does not contact the live basemap or verify new geographic coverage. Handoff
to #474 and #475 retains their combined release requirements.
