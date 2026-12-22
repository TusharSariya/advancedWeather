# Avalon backgrounds

B01 adds a Map and Satellite selector, cloud opacity and a shared Web Mercator projection. Weather state survives switching. Roads, shoreline and place labels render above cloud shading. Local assets are read through an explicit `--basemap-dir` argument. Startup and map interaction perform no external downloads.

Run the prototype server with `--port 8792 --basemap-dir /path/to/private/assets`. The directory holds `map.json`, optional `satellite.json` and `satellite.png`. A private `manifest.json` supplies a Unix `expires` timestamp and a `files` mapping from filename to SHA-256 digest. Expired or altered assets return unavailable. No source data belongs in Git. Missing assets produce explicit unavailable text. The sample covers a fixed Avalon footprint. Public town anchors remain illustrative.

## Sources checked 2026-12-22

[OpenFreeMap](https://openfreemap.org/quick_start/) serves OpenMapTiles geometry from OpenStreetMap. Its [offline terms](https://openfreemap.org/tos/) permit user-requested samples up to 3,000 tiles and 50 MB with at most four parallel requests and an identifying User-Agent. This prototype's manually approved sample used one metadata request and nine zoom-9 tiles. Water polygons are merged and outer sample edges excluded from shoreline rendering. Attribution remains visible.

[ESA WorldCover annual composites](https://esa-worldcover.org/en/data-access) provide Sentinel-2 true-colour imagery for 2021 through Terrascope. The layer is `esa-worldcover-s2rgbnir-10m-2021-v2_tcc`, under CC BY 4.0. The original composite has 10 m resolution. A rendered regional preview has coarser display resolution. It represents an annual composite, independent of the forecast slider.

The initial Terrascope request returned HTTP 400. An approved continuation retrieved WMS capabilities and a 512 × 512 preview using WMS 1.3.0, EPSG:3857 and TIME=2021-01-01. Display resolution is approximately 310 m per pixel in both directions in ground distance. Black patches over the ocean are provider gaps. A connection reset was conservatively charged at its full reserved byte limit. The successful image was 361,617 bytes.

Both provider acquisitions use the shared SQLite cache and budget ledger. B01 used one OpenFreeMap window and two explicitly approved 180-second Terrascope windows, with the same combined cap of 32 requests and 16 MiB per source. OpenFreeMap used 10 attempts and 345,396 bytes. Terrascope used 5 attempts and 5,267,742 accounted bytes including the conservative full reservation for a connection reset. Monetary cost was $0. Provider requests are separate from this read-only UI server. The private acquisition evidence records receipts and response sizes. Source assets and evidence remain local.

This is a display-specific addendum to the existing OpenFreeMap and ESA WorldCover entries in `docs/research/sources.csv`. The source inventory remains unchanged to preserve its pinned M4 digest.

The asset format uses a GeoJSON-like `features` array and `[west,south,east,north]` bounds in `map.json`. Features contain geometry and properties with `layer` equal to water, coast, transportation or place. Transportation uses the OpenMapTiles `class` and places use `class` and `name`. Coordinates are longitude and latitude. Merge water polygons and remove the rectangular sample boundary from coastline geometry before export. Clip derived geometry to the downloaded tile footprint.

For imagery, `satellite.json` contains the same bounds form and `year: 2021`. `satellite.png` must be a north-up EPSG:3857 render of exactly those bounds. Construct the manifest after exporting, using SHA-256 of each file and an expiry no later than the earliest source cache record. Copy only these assets and the manifest into a private directory, then pass that directory to the server. Open `/` for Map or `/?background=satellite` for Satellite. The server only reads these files and cannot acquire missing assets.
