# Road and obstacle lab (#299)

Development only: run Vite, visit `?offline=1&lab=1`, choose Lab → Road and obstacle lab. Production never registers the panel. Its preset imports are deferred until the gated panel mounts. The exploratory map grid is not a trip input.

Consumers dynamically import `model.ts` inside their own development opt-in gate. `compare(retainedReplay, {delay, obstacle})` validates the retained M1 Jupiter baseline, then returns independent before/after computeTrip traces, binding reasons, identity and validated #296 replay snapshots. `initial()` clears both overrides. Obstacle is clear, blocked or unknown. Delay uses the origin St. John’s preset; the obstacle preset copy is bound to destination Whitbourne. Coastal member a and Jupiter remain fixed. Return rows' top-level outcome and clearance describe the overlay; nested option/journey retain the underlying temporal/access trace, not obstacle evidence. No saved PVGIS evidence is modified.

All inputs are simulated and all results computed, not observations or calibrated forecast skill. Unknown clearance returns null minutes/success independently of temporal feasibility. Dates join in UTC and phase labels display America/St_Johns. Release/availability and valid time remain in replay snapshots.

From repository root:

```sh
npm ci --prefix poc/map/web
python3 -B poc/map/scene/generate.py poc/map/scene/output
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
npm run build --prefix poc/map/web
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/disrupt/check.config.ts
git diff --check
```

Actual: three Chrome tests passed, widths 320/375/1280, Vite 49299 and local FastAPI 8000. External network blocked. Baseline immediate-away 20, delay alone 5, obstacle alone 0, both 0, unknown null; home stays 20. Reset and unmount/remount restore 20. Invalid replay version shows unavailable with no cards; missing lab flag hides the panel. Panel width does not overflow. Delay and reset use keyboard Space/Enter. Obstacle uses native selectOption automation: headless macOS ArrowDown did not commit native menu selection, so full keyboard selection is a recorded verification limitation. No field validation. No CSV or relative document links added. Production build has the pre-existing chunk size advisory.
