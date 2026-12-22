# Buildings source view

Issue #529, parent #455. Checked 2026-12-22 with USD 0 incremental spend.

Open Source catalogue, Inspect local catalogue, Overture buildings, Open source view. Select St. John’s or Whitbourne and adjust the requested bearing. The north-up footprint diagram uses longitude correction at the coverage latitude. Choose a building from the keyboard-accessible selector or click its polygon. Orange footprints intersect the horizontal 1 km bearing ray; the selected footprint has a dark outline. The view links to the terrain bearing profile and preserves the map forecast and clock.

The panel reads `/api/extensions/v1/m4_terrain/buildings` from the local #470 service. Geometry, IDs, release, receipt, expiry, digest, coverage, attribution, source limitations, height status, provenance and intersection distances come from that retained response. Missing or invalid heights remain unknown. A known height is labelled as a provider attribute in metres, with no claim that it is measured rather than estimated. Observation age, vertical clearance and unresolved building parts remain unknown. Missing footprints do not establish open land.

A site or bearing change clears the previous geometry before requesting new data. Cancellation and a generation guard prevent late results from restoring old coverage. Missing, expired or malformed responses clear the drawing and selection. No provider URL is requested by the panel.

Production build, eight repository checks, `git diff --check` and real Chrome checks at 320 and 1280 pixels pass against the #470 backend and retained cache. The 2026-12-16.0 release supplies 2,498 St. John’s footprints (580 heights, including 381 Microsoft ML estimates and 199 OpenStreetMap attributes), and 69 Whitbourne footprints (11 Microsoft ML estimated heights). Remaining heights are unknown. At bearing 0°, St. John’s has 16 horizontal footprint intersections and Whitbourne has none; neither count establishes vertical clearance.

The successful browser responses are real retained provider data. The test reconciles selected missing, Microsoft estimated and OpenStreetMap heights, IDs, polygon counts, digest, geometry provenance and an intersecting distance with the API. A delayed actual response tests ordering. Only the 422 failure is injected. Both viewport runs pass with zero external requests, with the forecast clock preserved. Publication contains no raw feature payloads.

This bounded extract comes from PMTiles zoom 14, extent 4096, with quantized geometry, possible edge clipping and excluded building parts. These limitations come from the API and are visible alongside the geometry. The selected building also displays geometry source, parts and underground flags. Provider release is not a physical survey date. Heights attributed to Microsoft ML Buildings are explicitly labelled estimated; OpenStreetMap accuracy remains unspecified.

Run `npm run build --prefix poc/map/web`, start the standard local launcher on port 49529 with the qualified cache, then run `node poc/map/e2e/m4/ui/source-32/check.mjs`. `BASE_URL` can select another local instance. The test compares retained API feature counts, IDs, selected heights and digest with the UI at both public anchors, at 320 and 1280 pixels. It checks keyboard selection and bearing endpoints, unchanged forecast clock, no horizontal overflow, failure clearing, cleanup and blocked outside traffic. Only the delayed/error response is injected.

The [source contract](../../../source-buildings/README.md) describes the upstream source. Shared Site navigation belongs to #474 and release verification to #475. No provider calls, deployment or private collection were performed by this UI task.
