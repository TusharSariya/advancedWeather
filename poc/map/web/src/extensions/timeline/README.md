# Trip timeline sandbox

Trip → Trip timeline loads the real retained replay endpoint, then enters #290
trip mode. This sandbox does not edit M1 files, replace map valid time or use the
exploratory grid. Simulated clear interval: Jan 9 2027 22:00–22:20 NST. Joins use
strict UTC dates; display uses America/St_Johns. Release and availability remain
in the immutable retained replay. Computed results are not observations.

`model.ts` exports `Inputs`, frozen `BASELINE`, `calculate(inputs, clearIntervals?)`,
`Option`, `Phase`, `START`, `instant` and `local`. Options contain site IDs,
readiness, latest observing end, total and longest continuous usable minutes,
success, reasons and UTC phases. Overlapping clear intervals merge; separated
intervals never add toward the continuous goal. Fixed travel is 75 minutes each
way and pack-up 10. Home has no travel. Setup applies to both sites. The displayed
observing opportunity includes cloudy time; usability intersects stipulated clear
intervals separately. Missing observations are not represented as measured success.

`state.ts` exports `timelineState(context.app)`: shared per-app `inputs`, `options`,
`set(inputs)`, `reset()`, `subscribe(listener)`. Reads return independent values.
Consumers (#292–295, #299) must unsubscribe on close and gate rendering on
`replayMode(context).active`. State persists between panels. Invalid writes throw
without publishing a new state. Restore resets every input to frozen defaults.

## Reproduce from repository root

```sh
npm ci --prefix poc/map/web
npm run build --prefix poc/map/web
node poc/map/web/src/extensions/timeline/model.test.mjs
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/scene/generate.py poc/map/scene/output
poc/map/server/.venv/bin/python -m uvicorn poc.map.server.app:create_app --factory --host 127.0.0.1 --port 49291
# Separate terminal:
node poc/map/web/src/extensions/timeline/check.mjs
git diff --check
```

Actual results: build passes (existing bundle-size warning). Model assertions
pass: home ready 20:45; departures 20:30/20:45 ready 22:00/22:15; baseline usable
20/20/5 minutes; deadline 23:25 gives away latest end 22:00. Negative setup,
ambiguous date and impossible calendar date reject. Excessive setup yields zero
usable minutes and explanation. Two separated six-minute windows yield twelve
total but six continuous minutes and fail. Browser checks pass against the built
application and real local production API, with external requests blocked, at
320/375/1280 pixels: panel entry, deadline change using keyboard Enter, restore,
and no page horizontal overflow. No stub replay response is used. M1 remains
unchanged. Relative links and CSV checks are inapplicable (none added).

Limitations: fixed synthetic travel/access assumptions; no field validation,
probability, route traffic or weather-provider requests. Bars provide a shared
axis; the accompanying text provides exact accessible phase times. Infeasible
options omit unperformable observing/return phases and explain the conflict.

Desktop replay/layout regression: `node poc/map/web/src/extensions/timeline/layout.test.mjs`
simulates the layout extension's footer-based panel measurement at 1280×800 with
the explorer timeline hidden. Actual result: footer top 767, bottom 800, panel
height 675; final reset control reachable by keyboard and attribution visible.
Exiting replay restores ordinary absolute positioning. The fix applies only
above 700px with both layout and replay active. This isolated regression does
not substitute for a combined layout-extension integration check.
