# WeatherNext run readiness

Refs #499. Open Source catalogue, inspect the catalogue, expand WeatherNext dissemination and choose Open source view. The panel accepts the trip start and end in UTC, inspects the existing local package catalogue and lists any WeatherNext candidate metadata. Changing the window clears the previous result. Invalid windows and unavailable catalogues prevent selection.

The current contract has no verified WeatherNext member package or readiness sentinel. Candidate timestamps alone cannot establish completed leads or member continuity. The UI withholds selection until #460 supplies those facts. The complete-run versus newer-partial-run acceptance remains open. No synthetic run is displayed as provider evidence and no provider fetch is performed.

Run the local server with the existing offline dependencies and permitted store on port 49499, then run the following.

```sh
node poc/map/e2e/m4/ui/source-02/check.mjs
npm run build --prefix poc/map/web
git diff --check
```

The test supports BASE_URL and passed in Chrome at 320 and 1280 pixels. It uses catalogue navigation, keyboard submission, invalid-window and failed-response cases, checks persistent forecast canvas and zero external requests. Production build passes. No campaign write, spend or acquisition occurred. #474 and #475 still need combined release verification and real readiness evidence.
