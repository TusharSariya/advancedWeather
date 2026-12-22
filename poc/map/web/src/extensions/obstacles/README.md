# Obstacles and glare (#283)

Open **Terrain → Obstacles & glare** in the real extension selector, then select St. John’s or Whitbourne. Native checkboxes independently toggle building, vegetation and directional light. The bearing strip overlays separate rows, with exact angular bounds and provenance in adjacent text. Unknown canopy extent has no invented graphic. No sectors are assigned to unsupported pins.

`model.ts` exports `Sector`, `sectors`, `evaluateSector(sector, azimuth, altitude)` and `evaluateSectors(azimuth, altitude, enabledIds, optionalSectors)`. Angles are degrees clockwise from true north; bearings must be in [0,360). Wrapped sectors are supported and boundaries included. Heights are angular elevations, not metres. Geometry returns blocked, above-obstacle, outside-sector, unknown or not-applicable. Glare is independently warning, outside-sector, unknown or not-applicable. All results retain actualClearance=unknown. Consumers such as #284 can maintain their own enabled IDs without mutating fixtures. No listeners or global state are created by the evaluator.

The UI uses the active selection's UTC valid time and retained #21 Jupiter comparison (#18 track) through the horizon API. Unsupported times/targets show unavailable geometry. Static synthetic sectors are not forecasts and have no release/availability claim. The retained coarse terrain is contextual only; no surface sample is interpreted as a building. The assumed 50 m ellipsoid height and terrain reference are not interchangeable. Actual local clearance, canopy extent and sky brightness remain unmeasured. No height grid, panorama, live provider or external request is required.

## Reproduction

From repository root:

```sh
npm ci --prefix poc/map/web
npm --prefix poc/map/web run build
poc/map/web/node_modules/.bin/playwright test --config poc/map/web/src/extensions/obstacles/playwright.config.ts
git diff --check
```

Actual results: production build passed; four tests passed in installed Chrome, with external browser network blocked and `?offline=1`. Production preview binds loopback port 49283. At 320/375/1280 px the real registered panel supports keyboard Space toggling, empty selection, empty enabled set, reopening, and no panel horizontal overflow. API-negative tests cover absent height, unknown canopy extent, null/NaN/out-of-range bearings, and wraparound. A 10° target behind the 12° building is blocked; a 13° target is above that simulated obstacle. Adding glare changes only its warning, leaving building geometry identical. These are computed fixture results, not observations.

Limitations: the browser run deliberately has no scene API, so its missing-scene proxy failure exercises unavailable target geometry, not a successful frame playback. The reusable evaluator tests the successful geometry directly. The overall application build retains its existing large-bundle warning. No CSV or relative documentation links are introduced.
