# Capture readout

Issue #656 adds visible per-layer capture times under the shared scrubber. The selected valid instant remains above it. During loading, matching catalogue receipts are labelled indexed. Qualified frame receipts replace them when available. Missing frames show unavailable. Parent receipts determine the latest required capture for derived fields. Run, provider issue time, precipitation interval and constituent UTC timestamps are expandable. Unknown metadata stays unknown. Past frames are labelled earlier forecasts captured later.

Run and receipt transitions appear as amber marks under the range. They are computed once per layer/model combination. The mounted range survives updates. Open timestamp details persist while the selected hour changes. Receipt values come from retained records and remain unchanged across reload.

Run the prototype server with the existing local Python environment and retained basemap directory as described in timeline.md. Fixture checks and offline Chromium checks at 1366, 390 and 320 px covered Home/End, rapid scrubbing, both towns and views, preserved time, no page overflow and no script errors. Capture-specific checks verified latest parent selection, missing receipt, unavailable frame, different receipts and unchanged capture after reload. All screenshots remain private. Provider issue times are often unavailable. No acquisition occurs here.

Run `node --test docs/experiments/map-first-review/prototype/test_capture_readout.mjs` for disconnected receipt and catalogue precedence tests against the actual UI functions.
