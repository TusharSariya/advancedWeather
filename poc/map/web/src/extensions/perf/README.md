# Offline playback performance (#302)

This benchmark measures production components with simulated inputs and a deterministic local map double. It is computed performance evidence, not field observations, forecast skill, a GPU map benchmark, or an INP measurement.

Run from the repository root with Chrome installed:

```sh
npm ci --prefix poc/map/web
node poc/map/web/src/extensions/perf/run.mjs
git diff --check
```

The runner binds only `127.0.0.1:49302`. It exports original #256 commit `5977cb83423354dbc4f613298a7652e648dc0b98` with `git archive` into an automatically removed temporary directory, verifies identical dependency locks, and uses the same pinned installed dependencies and Chrome process for both modes. It generates the frozen v1 cloud/fog fixture locally. All external browser requests are blocked. No server on port 8000, providers, credentials or billable services are used. Reruns write `$TMPDIR/weather-perf-results.json` (or `PERF_OUTPUT`), leaving the historical evidence file unchanged. Avoid concurrent builds/browser tests when comparing results.

`harness.html` and `harness.js` are explicitly loaded test entry points, excluded from production extension discovery. They import the real controls, frame controller, weather renderer and, for expanded mode, the complete extension runtime. The original uses archived components; expanded uses the current checkout and opens the production Wind movement panel with particles enabled. Wind responses are labelled synthetic constant 4 m/s east and 2 m/s north, valid v2 metadata and binary buffers. Other panels are registered but inactive. No claim covers simultaneously active comparison modes or every expanded scene.

Each mode performs 110 sequential warm seeks, alternating frames 7 and 6, starting with a changed frame. A 10 ms pause allows neighbor prefetch before each input. Timing starts immediately before dispatching the actual range control's input event, and ends only when ready state, committed local-time text, layer visibility, and 1,024 backing-canvas alpha samples in **each** weather plane match the committed verified frame. The cloud row must contain nontransparent pixels. Expanded mode additionally requires the matching UTC wind text, nonzero vector count and nontransparent wind canvas pixels. The canvas readbacks and polling overhead are included. This measures input-handler-to-committed-text-and-backing-pixels, not trusted hardware-event dispatch, physical screen scanout or GPU presentation. Quantiles use nearest rank; every sample, including failures/timeouts, remains in the report.

The proposed gates are p95 below 250 ms, decoded payload at most 64 MiB, and zero pending animation callbacks after 20 lifecycle cycles. Payload accounting inspects actual retained v1 frame arrays at seek boundaries, charging eight bytes per number, plus expanded wind values and their complete validity backing buffers (1.125 MiB). Two weather canvases add 8 MiB reported separately. JavaScript object overhead, transient raster arrays, browser heap, detached shell resources and GPU textures are outside this accounting; it is not a heap profiler or proof of total memory bounds.

Cleanup mounts and disposes 20 real frame controller/weather renderer pairs; expanded additionally disposes and remounts the complete production extension runtime with active wind each cycle. Each controller starts playback before disposal. The harness records cache, source, layer, listener and pending animation counts per cycle and drains another 1.1 seconds after final disposal. The production controls shell has no disposer, so a single shell is retained: full application-shell mount/unmount safety is **not established**. Extension and weather-renderer ownership are tested independently.

A separate negative case starts frame 15, delays its response by one second while deliberately ignoring cancellation, then selects frame 6. It records all ready commits and verifies frame 15 never commits and final text/pixels stay on 6 after the delayed completion. This sample is never mixed into warm quantiles. Another negative case allocates 65 MiB of retained numeric weather arrays and must flag the 64 MiB budget violation before releasing them.

Chrome's specific Canvas2D frequent-readback advisory is preserved in `warnings`; all other console warnings/errors and page errors fail the run. Sample failures, budget failures and cleanup failures produce a nonzero exit. Earlier smoke attempts exposed an archive import-resolution problem, incomplete map-double shell elements and an edit-triggered reload; those harness defects were corrected before the final measurement. An intermediate complete run exited 1 because readback advisories were treated as errors; its 220 seeks and lifecycle checks passed. Advisory classification now retains their full text without classifying them as application failures.

See [the extension contract](../README.md), [weather renderer](../../weather/README.md), and [frame controller](../../frames/README.md). No CSV files are changed.

## Recorded run

Historical raw samples and per-cycle counts: [evidence.json](evidence.json). Measured 2026-12-22T02:36:01.043Z on Apple M4 Pro, Darwin 27.0.0 arm64, Node v26.5.0, Chrome 159.0.8154.113. Dependency pins: Vite 8.4.5, TypeScript 7.1.2, Playwright 1.66.1, MapLibre 6.23.1. Other project browser/build work was paused during this run.

| Mode | Samples | p50 ms | p95 ms | Peak decoded MiB | Warm requests | Total requests |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| original | 110 | 30.6 | 34.1 | 3.000 | 110 | 147 |
| expanded | 110 | 58.0 | 60.1 | 4.125 | 550 | 706 |

Expanded p95 increased by 26.0 ms. Both modes passed the 250 ms and decoded-payload gates. Warm requests include actual neighbor-prefetch and v2 wind requests; these are warm component/cache seeks, not a guarantee of zero requests. Each mode retained all 110 samples with zero sample failures or application errors. The run exited 0.

Original: separate delayed-case elapsed 1159.5 ms, exactly one delayed response, 4 requests including recovery, no frame-15 ready commit, final ready/text/pixels on frame 6. Cleanup made 29 requests. All 20 cycles reported zero retained controller cache, removed renderer sources/layers/listeners and zero pending animation callbacks; final drain also zero. Deliberate 65 MiB leak flagged. 2 Canvas2D readback advisories retained.

Expanded: separate delayed-case elapsed 1193.2 ms, exactly one delayed response, 8 requests including recovery, no frame-15 ready commit, final ready/text/pixels on frame 6. Cleanup made 140 requests. All 20 cycles reported zero retained controller cache, removed renderer sources/layers/listeners and zero pending animation callbacks; final drain also zero. Deliberate 65 MiB leak flagged. 23 Canvas2D readback advisories retained.

`node --check` passed for both JavaScript files. Relative README links resolve, JSON parses, and `git diff --check` passes. No new dependencies or lockfile changes. Full application-shell cleanup, GPU presentation latency, realistic wind/provider variability and concurrent multi-panel modes remain unmeasured.
