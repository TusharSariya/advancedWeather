# Combined local simulation walkthrough

This development-only panel combines the seven #296 presets with the #297 front
model, #298 validated local field transport and availability decision, and #299
retained M1 comparison. It supports #262's combined walkthrough. Results are
synthetic computed evidence, not observations or measured forecast skill.

Open `http://127.0.0.1:49300/?offline=1&lab=1` and choose **Lab · Combined
simulation walkthrough**. Both query switches and Vite development mode are
required. The panel implementation is dynamically imported behind that gate.
No routes are added. Production strips this panel's controls and implementation.

Select a preset and press Step twice. Playback is deliberately manual: Pause
pauses the application clock, and there are no wall-clock simulation callbacks.
Reset discards traces, cancels pending work, clears fault state and overlays, and
returns the exploratory clock to its entry frame. Switching modes selects a
compatible preset. Closing restores original selections, clock position and
play state. After an input failure Reset is required before retrying, avoiding
partial replay advancement. After the second step focus moves to Reset so Escape
can close the panel using the existing keyboard handler.

Trip mode uses the retained replay endpoint and verified comparison baseline:
leave-now falls from 20 to 5 usable minutes after 15 minutes outbound delay.
The blocked event is bound to Whitbourne. Receipt keeps the original 00:00Z
cutoff and shows the later 00:15Z decision separately. Outage first clears the
map overlay, then seeks the actual shared clock and requests the recovered
latest frame. Front/fog/conflict request validated local rasters; conflict reports
independent A/B values at the illustrative coastal cell. Grid and M1 modes do
not mix their clock semantics.

Trace serialization is constructed from validated presets and fixed result
fields. It never serializes arbitrary selections, errors, coordinates, URLs,
transport IDs or raw retained inputs. Preset seed 296 is stable metadata. UTC
joins are preserved; the application timeline displays America/St_Johns.

## Reproduce from repository root

```sh
npm ci --prefix poc/map/web
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/scene/generate.py poc/map/scene/output
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/labdemo/check.config.ts
npm run build --prefix poc/map/web
git diff --check
```

The test configuration starts Vite on loopback port 49300 and the local API on
8000. Those ports must be free. Chrome must be installed. Browser requests to
non-loopback hosts are blocked. No live provider or billable service is used.

The browser suite compares two complete two-step traces for all seven presets
at 320, 375 and 1280 CSS pixels, with keyboard activation and overflow checks.
It asserts fog on/off, advancing front, A/B difference, delay to five minutes,
blocked away window, original/later receipt selection, outage then recovered
next frame. Additional tests hold and cancel a replay response across a mode
switch, reject malformed retained input, and Escape after completion restores
the visible frame-6 timeline. Missing opt-in leaves no panel registration.

Reusable selectors for #303: `[data-labdemo]`, `[data-lab-mode]`,
`[data-lab-preset]`, `[data-lab-step]`, `[data-lab-pause]`, `[data-lab-reset]`,
`[data-lab-status]`, `[data-lab-trace]`. A completed trace is a JSON array with
exactly two entries; disabled Step alone also occurs while a request is pending.

## Results and limits

Local Chrome checks exercise the real Vite application and local API rather
than mocked field data. Build and whitespace validation pass. Production asset
search finds neither the walkthrough title nor `data-lab-step`. Vite retains its
existing bundle-size warning. No standalone lab server routes are introduced.

Earlier checks caught asynchronous clock readiness (`rendering` precedes
`ready`) and premature trace comparisons; these are covered by the final tests.
The renderer uses the existing synthetic grid and illustrative cells, not a
physical cloud/fog forecast. Conflict evidence is raw model disagreement, not
calibrated probability. Desktop Chrome at phone widths does not establish
mobile-device performance, screen-reader behavior, or cross-browser support.
