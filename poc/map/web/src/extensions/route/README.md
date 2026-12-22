# Journey passage weather

Trip group panel `route` is discovered by the real application. Enter Frozen Jupiter trip or Trip timeline first. Its schematic connects the two illustrative towns; it is not a road route. Itinerary phases come from shared `timelineState`, including setup, observing opportunity, pack-up and return. Opportunity does not mean clear weather. Times display in America/St_Johns and joins use UTC.

For the integrated trip view, import `journeyTrace(inputs, scenario, cutoff, evidence?)` and `Journey`, `Sample` from `model.ts` (also exported by `index.ts`). The pure function returns outbound passage UTC, exact-match condition, optional provenance and the computed timeline option for each travelling departure. `samples` supplies baseline simulated evidence. Consumers subscribe to shared timeline state and replay mode; do not invent a second valid time. No weather grid, provider or map frame is sampled. Release and actual availability must both precede cutoff. Missing scenario, time or available evidence returns unknown. Return weather has no supplied samples and is not inferred.

The panel stops displaying journeys outside replay mode and removes listeners on close. The checkbox removes the later sample without editing the timeline or stipulated Jan 9 22:00–22:20 interval. Changing departures in Trip timeline changes this panel on reopening. No new network requests are made by this extension.

## Reproduce from repository root

```sh
npm ci --prefix poc/map/web
npm run build --prefix poc/map/web
node poc/map/web/src/extensions/route/model.test.mjs
npm run dev --prefix poc/map/web -- --port 49292
# In another terminal:
node poc/map/web/src/extensions/route/check.mjs
git diff --check
```

Node 26 and installed Chrome were used. Actual results: build passed (existing large-bundle warning); model checks passed for 21:00 dry, 21:15 fog, missing later sample, unavailable evidence, unsupported scenario and changed departure. Usable minutes remain 20 and 5. Real-app browser checks passed at 320/375/1280 CSS px, including keyboard sample removal, unknown rendering, no page overflow and clearing results on mode exit. Browser tests use offline mode, block external requests and stub only the retained replay response needed to enter the shared timeline. This verifies client integration, not production API contents or real weather. Node type stripping emits its experimental warning. No CSV or relative documentation links were added.

Limits: samples are synthetic point conditions only; no interpolation, forecast calibration, field observations, safe-travel assessment, navigation or GPS. The schematic is deliberately separate from geographic road geometry.
