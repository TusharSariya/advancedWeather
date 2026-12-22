# Frame controller (#253)

Import `FrameController`, `Frame`, `Renderer` and `Ticket` from `./index`.
Construct with the fetched manifest, subscribe, then `seek(6)` to start paused.
`state.requestedIndex` changes immediately; `state.displayed` is the immutable
validated frame shared by text and both overlays. Cloud and fog arrays preserve
255 independently. `localTime(frame)` uses America/St_Johns. Decision time never
moves. No UI or map library is required for text readiness.

`seek(index)`, `step(delta)`, `play()`, `pause()`, `retry()`, `dispose()` control
lifecycle. `setScene(manifest)` clears cached data and restarts at 6. The frozen
v1 contract is the only supported scene version; future versions require an
explicit contract update. Unknown versions fail before any request.

Call `setRenderer(renderer)` for a ready map and `setRenderer(null)` for known
outages. Renderer instance identity must change for every recreated map. `hide()`
must synchronously hide both weather layers. `prepare(frame,ticket)` stages both
planes while hidden and returns the exact ticket after completion; it must never
reveal overlays itself. Only `reveal(ticket)` commits both overlays. Tickets bind
scene, index, generation and map identity. `RendererDouble` supplies controllable
completions. Presentation-only visibility and opacity changes belong to the
renderer and do not call seek or download weather.

Example transition: seek 5 → loading with old text and hidden weather → seek 6 →
loading → validated frame 6 text, rendering → matching acknowledgement → ready
with both overlays. Late completion for 5 has no effect. A foreground deadline
(default 10 seconds, configurable `deadlineMs`) covers fetch, decoding and digest
validation. Data failure clears text; render failure retains validated text.
Both pause playback and expose retry via their distinct error status. A fake
`Clock` can replace `set` and `clear`. Fetch is injectable. Prefetches use low
priority, only adjacent indices, and failures do not change displayed state.

## Reproduce from repository root

```sh
npm ci --prefix poc/map/web
node --experimental-strip-types --test poc/map/web/src/frames/controller.test.mjs
npm run build --prefix poc/map/web
git diff --check
```

Expected and observed: seven offline test groups pass; TypeScript and Vite build
pass. Existing Vite bundle-size warning remains. Tests regenerate synthetic bytes
using the original Python generator, then use local responses, controllable
promises and a fake deadline/playback clock. Covered negatives: foreign URL,
missing frame, wrong timestamp, length, illegal channel byte, digest mismatch,
stale success/failure, never-settling foreground load and render, late retry
completion and failed prefetch. Positive checks include all four requested local
times, unknown channel independence, immutable arrays, endpoint steps, dedup,
three-frame cache, playback cadence/end and disposal. These are fixture results,
not field observations. No external provider requests or browser rendering are
part of this controller test. Short event-loop waits drain native digest promises;
all controller deadline and playback progression uses the injected clock.
