# Frozen Jupiter trip mode

The Trip → Frozen Jupiter trip panel loads the local retained M1 trace. Entering
trip mode is a presentation action, not a change to the immutable replay.
A persistent M1 Exit button remains available when changing panels. Exit restores
the previous selection, requested frame and playback state. Exploratory timeline,
readings and layer controls are hidden, playback paused and its renderer detached.
The retained trace is never calculated from the exploratory grid or map frames.
Frame 6's 01:30Z happens to match the stipulated 22:00 NST interval start; this is
not weather evidence. Release, availability and valid times are not interchangeable.

`trace.ts` exports `loadReplay(signal)`, `validateReplay`, `Replay`, `ReplayOption`
and `REPLAY_SCENE`. Returned objects are recursively frozen. `mode.ts` exports
`replayMode(context)` with `active`, `enter()`, `exit()` and `subscribe(listener)`.
Consumers must unsubscribe when their panel closes. Mode lifetime spans panels;
application cleanup exits it. Call enter only after a valid trace is loaded.
Selection scene becomes `jupiter-trip-m1`, source `retained-m1`; these identifiers
must not be submitted to exploratory adapters. The retained trace contains the
original decision, selected snapshot, options, cases and scoring unchanged.

## Reproduce from repository root

```sh
npm ci --prefix poc/map/web
npm run build --prefix poc/map/web
npm run dev --prefix poc/map/web -- --port 49290
# In another terminal:
node poc/map/web/src/extensions/replay/check.mjs
```

Actual results: offline Chrome passed at 320, 375 and 1280 CSS pixels. The real
panel loads a stub of retained evidence, enters mode, hides computed explorer
visibility and exits using keyboard Enter. Invalid version, mixed scene and
absent trace are rejected. Retained options assert 20, 20 and 5 minutes. Build
passes. The browser harness blocks external requests and does not start a weather
API; real grid rendering and resumed playback are therefore not validated by it.
These are simulated inputs and computed evidence, not field observations or
calibrated probabilities. No live providers, infrastructure or paid reads.
