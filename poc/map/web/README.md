# Newfoundland map shell (#251)

Local-only map proof of concept. Run from this directory:

```sh
npm ci
npm run build
npm test
npm run dev
```

`dist/` is generated locally and ignored. The Vite `/api` proxy targets `http://127.0.0.1:8000`; the later server supplies that endpoint. Dependencies are exact-pinned with a lockfile. Playwright uses the locally installed Google Chrome (`channel: chrome`), not a downloaded browser; its version depends on the machine (tested Chrome 159.0.8154.113). Tests enable software WebGL and block external requests. `/?offline=1` uses a source-free synthetic navy style, never geography evidence. `/test-manifest.json` is an empty synthetic manifest, not the future server contract.

## Composition contract

`src/main.ts` owns composition. Later controls may import frames/weather/controls modules there; those directories are reserved. `#layer-controls`, `#timeline` and `#readout` exist before map construction. Start local data loading independently of the map. The exported `basemap` supplies `getState()`, `getMap()` (undefined unless ready), `labelLayer()` (first symbol layer; insert weather below it), `fit()`, `zoom(delta)`, `select(id)`, `retry()`, `destroy()` and `getGeneration()`. The factory `createBasemap` accepts state and site callbacks. `#app` dispatches `mapstate` and `siteselect` custom events and exposes `data-map-state`. Every retry invalidates the old generation and removes its map. Consumers must re-register layers for each new ready map; unavailable hides the entire renderer so unregistered weather cannot remain visible. Subscribe before creating a map if initial loading matters. `window.basemap` is development-only.

Map bounds: [-60.5,46.25,-52,51.85], longitude first. Two illustrative town buttons and anchored markers select St. John’s [-52.71,47.56] or Whitbourne [-53.55,47.42]. They do not claim observing access. Pan/zoom uses MapLibre keyboard/touch handlers; pitch and bearing are locked at zero, repeated worlds disabled. Fit reserves 155/335 px top/bottom and 35/55 px left/right on phones; desktop uses 90/155 and 40/80 px. Padding scales down to preserve positive drawable dimensions in short containers. Opposing 20 px marker badge offsets and leader lines separate the two nearby town anchors. Reserve top-left HUD and bottom 165 px for controls/readout/timeline, attribution in its own footer. At 320 px the shell fits a 680 px viewport and can scroll vertically on shorter screens to retain controls. No geolocation, tracking, or persistent selection storage.

Failure fixtures: `?offline=1&fail=renderer` simulates construction failure; `fail=timeout` withholds readiness for the actual ten-second timeout. `basemap.fail()` simulates loss after readiness. A failed style emits unavailable and exposes Retry. Data and timeline remain usable. A retry creates a new renderer; it does not retry data fetches.

## Validation report, 2026-12-21

Build: TypeScript and Vite passed; dist produced. Vite reports a roughly 1 MB main JavaScript chunk plus separate 506 KB map worker (uncompressed), an acknowledged POC bundle-size limitation.

Offline expected/actual: 320 px and 1440 px ready with no horizontal overflow; town selection coordinates, fit/zoom and zero bearing/pitch; loss-to-unavailable then retry generation 2; constructor failure; real ten-second timeout; failed style request; independent local fixture request after renderer failure. Seven browser cases pass, including 320×680 bounding-box assertions for separate markers, town controls, summary, timeline, status and attribution. These tests establish lifecycle and layout behavior, not coastline or road correctness. Screen-reader, physical touch and real geographic alignment validation remain incomplete.

The separately triggered single headed Chrome smoke session had an 85-second close timer, island fit only, with external-host allowlisting. At the five-second checkpoint: one request to `tiles.openfreemap.org`, zero response body bytes, still loading, no visible coastlines, roads or town labels. The style request had not returned; no denial, throttling, unexpected host or cost prompt observed at that checkpoint. The paused inspector did not report completion at the deadline; the process was explicitly interrupted afterward. The exact shutdown time and final transfer were not captured, so the initial count is not claimed as the complete session total. No Avalon detail or repeat live session was attempted. Root cause is unresolved provider/network readiness, not established as a provider outage. Live geography checks remain blocked. The source-free fixture cannot substitute for them. Provider quick start advertises Dark among its styles; its static code example documents Liberty, so the Dark endpoint still requires a successful live verification.

Before any future separately authorized live session: review [source intake](../../../docs/data-sources/README.md) and [dated provider note](../../../docs/research/landscape.md), use one interactive session <=90 seconds, island fit and Avalon only, stop on denial/throttle/unexpected hosts/cost prompt, no tile collection/cache or automatic retry. Expected 100–300 requests / 5–30 MB, record actual count and bytes through browser network tools. Terms and privacy reviewed 2026-12-21; linked attribution always visible, including failure.

Modern web guidance used native buttons, visible focus indicators, responsive layout and reduced-motion-friendly immediate camera changes; volatile scroll-axis-lock was not used. Automated tests are not a complete accessibility audit.

### Supervised session 2 (orchestrator-provided evidence)

Separately authorized and supervised by the orchestrator on December 21, 2026 NST: `fd67c64` built dist served by #252, Chrome 159.0.8154.113 at 1280×800. Duration 29.409 seconds. Only `tiles.openfreemap.org` contacted: 42 requests, 36 finished with 1,269,888 response-body bytes; six cancelled/failed during zoom, including ERR_ABORTED. Initial island fit ready at 4.03 seconds after 11 requests. `/styles/dark` and `/planet` returned 200. Coastlines, water, roads, town labels, attribution and correctly placed town indicators were observed at island fit and Avalon detail. No denial, throttling or cost prompt. This establishes real geography for that revision and supersedes the original blocked geography check while preserving its incomplete session record above. This worker performed no further live session.

The final correction makes desktop island fit larger, prevents phone zoom controls covering markers, and brightens basemap text with navy water and blue-grey background via MapLibre paint setters at style load. It targets background, water fills and text symbols only before downstream weather registration. These final paint adjustments are offline-verified and were not part of supervised session 2; their live appearance remains to be visually checked. Attribution remains unchanged.
