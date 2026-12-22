# Simulated field v2

These deterministic inputs are experiments, not observations or measured forecast skill. The optional router is discovered by the existing application. No download, disk fixture or cloud service is required. Start the API from the repository root using the existing server command. V1 remains unchanged.

Base URL: `/api/extensions/v1/fields`.

- `GET /catalogue`: grid, 19 UTC valid times, scenarios A/B, units, ranges and levels.
- `GET /slice/A/6/cloud_total?level=0`: metadata including SHA-256 and exact byte count.
- `GET /raster/A/6/cloud_total?level=0`: 65,536 float32 little-endian values followed by 65,536 uint8 validity flags. A zero flag means unknown regardless of its placeholder value. Never interpret zero wind as missing.
- `GET /point/A/6?c=234&r=198&level=0`: all fields and independent validity flags at one cell.
- `GET /series/A?c=234&r=198&level=0`: 19 points in frame order.
- `GET /profile/A/6?c=234&r=198`: points at 100, 500 and 1500 m above ground.

Point/profile/series reads calculate only the requested cells. Raster generation evaluates only the selected field after common spatial quantities; the cache retains at most 24 slices (7,864,320 payload bytes). Each slice is 327,680 bytes. The complete 2 scenarios × 19 frames × 16 fields × 4 levels matrix would be 796,917,760 bytes; it is not materialized. No automatic refresh or persistent retention. Consumers should request only active layers and limit concurrent raster requests to two; sequential metadata/body fetches share the server cache.

Grid is the frozen v1 Web Mercator sampling grid, north-west row-major, bounds west/south/east/north. West/north edges are included; east/south excluded. Surface is level 0. Scenario A reproduces v1 total cloud and fog including byte-255 unknowns; other fields use smooth deterministic spatial/temporal waves and an illustrative temperature lapse rate. Scenario B changes cloud total. Sublayers overlap: never sum them into total. Middle cloud is independently unknown at the coastal cell at 500 m, all frames. Release and actual availability are explicitly unknown, so valid times alone do not establish historical availability.

Frame 6 probe table (surface):

| Scenario / cell | Low % | Middle % | High % | Total % | Fog | East/north m/s |
|---|---:|---:|---:|---:|---:|---|
| A coastal (234,198) | 60 | 50 | 10 | 80 | 1 | 4 / 0 |
| A Whitbourne (209,204) | 15 | 12.5 | 2.5 | 20 | 0 | spatial formula |
| B coastal (234,198) | 22.5 | 18.75 | 3.75 | 30 | 1 | 4 / 0 |

## Reproduce

From the repository root after the existing locked dependency setup:

```sh
poc/map/server/.venv/bin/python -B -m unittest poc.map.server.extensions.fields.test_fields -v
node --test poc/map/web/src/extensions/fields/client.test.mjs
npm run build --prefix poc/map/web
git diff --check
```

Actual results: four server tests pass, including exhaustive equality to all 19 v1 cloud/fog frames; regenerated A/B middle-cloud rasters have identical bytes and hashes. Wrong units, ranges, grid order, byte count and invalid route selections are rejected. Coastal sublayers, zero north wind, independent missing middle profile, 19-frame series and 3-level profile pass. One client test passes with grid/clock edge cases, zero sampling, wrong units/ranges/grid/hash and corrupt payload rejection. TypeScript and production build pass (existing bundle-size warning). FastAPI reports a dependency deprecation warning. No CSV files or relative Markdown links are introduced. No field observations, forecast calibration, UI screenshot or frame-rate measurements are claimed.
