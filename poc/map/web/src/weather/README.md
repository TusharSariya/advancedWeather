# Weather overlays (#254)

`index.ts` exports `WeatherRenderer`, `WeatherSelection`, `sample`, `cellCentre`,
`raster`, `corners` and `legend`. These are simulated cloud fractions and fog
flags, never observing-success probabilities. Missing channels remain independent.

On basemap readiness, construct `new WeatherRenderer(map, labelLayerId)` and
pass it to `FrameController.setRenderer(renderer)` from [#253](../frames/README.md).
The optional label layer ID inserts both rasters below labels; DOM markers remain
above the canvas. On basemap loss call `controller.setRenderer(null)` and dispose
the old renderer. After style reload construct a fresh renderer and attach it
again. Style reload and context loss invalidate existing tickets automatically.
Only a new validated frame handshake can reveal pixels. Do not call `reveal`
directly from controls. `hide` invalidates pending preparation synchronously.

Controls call `setLayer('cloud' | 'fog', visible, opacity)` with opacity in [0,1].
These settings never change bytes or trigger downloads. Use exported legend text
in visible DOM text alongside the controls, including the missing-value key.
`WeatherSelection.select(lon,lat)` retains coordinates; `read(state.displayed)`
returns updated numeric readings with column, row, units and UTC valid time.
`null` means unknown for that channel; `false`/0 are known values. Named
`outside-coverage` and `unavailable` states are distinct. Local-time formatting
belongs to the controller. Samples require no canvas, map or WebGL.

The 1024-square textures allocate four pixels per grid cell for categorical
hatching; nearest sampling and zero fade preserve edges. MapLibre receives degree
corners NW, NE, SE, SW. Every prepare recreates both hidden sources to refresh GPU
textures, avoiding cached pixels from earlier frames. Raster work allocates one
buffer per plane, without per-pixel arrays. There is no playback performance claim.

From repository root:

```sh
npm ci --prefix poc/map/web
npm run build --prefix poc/map/web
(cd poc/map/web && npx playwright test --config src/weather/browser.config.ts)
git diff --check
```

The harness uses Vite, installed Chrome, software WebGL and original #250 Python
frame bytes. External browser requests are blocked. Expected and observed: frame
6 reads (234,198)=80%,true and (209,204)=20%,false; NW fiducial=100%,true;
independent missing channels remain null. West/north inclusive, east/south
exclusive. Chrome samples nonzero pale cloud pixels after panning at zoom 6 and
10; hiding both or zero opacity produces bare black map pixels. Replacing cloud
with known zeros produces black pixels, verifying refreshed textures. Delayed
prepare followed by hide rejects its obsolete completion. TypeScript/Vite pass
with the existing bundle-size advisory.

Limitations: this is an offline rendering harness, not live-provider validation.
The bare background does not establish real coastline or label legibility. High-zoom vertical edge pixel checks at both named site cells pass within three
red-channel levels of independent expected values on either side. Full
controls integration, horizontal rendered boundary probes and controller-driven failure/
retry scenarios still need integration coverage; do not treat this report as
completion of every issue acceptance check.
