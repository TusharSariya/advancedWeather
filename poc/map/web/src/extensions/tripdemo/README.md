# Complete trip walkthrough (#295, combined #261 demo)

Open Sites → Sites to trip, add St. John’s and Whitbourne, preview and confirm.
The receiver opens Trip → Complete trip walkthrough, loads the retained M1 API,
validates its version, target, aliases, cutoff, snapshot and baseline outcomes,
and enters the shared replay mode. Map weather is not a trip input.
Return restores the map selection and focuses Preview trip switch. Closing the
panel exits replay and focuses the explorer selector. The global exit clears
results. Reset restores the simulated baseline. No provider calls are made.

`computeTrip(inputs, counterfactual, access, cutoff)` in `model.ts` is the
reusable #299 interface: it combines shared timeline, outcomes, route and access
models. Unknown access or clearance suppresses destination outcome and gain.
Temporal impossibility can still report zero minutes with assumed inputs.
All evidence is synthetic; these are computed feasibility checks, not observed
access, safe routing, forecast skill, calibrated odds or resolved-detail claims.

From repository root:

```sh
npm ci --prefix poc/map/web
python3 -B poc/map/scene/generate.py poc/map/scene/output
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
npm run build --prefix poc/map/web
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/tripdemo/production.config.ts
git diff --check
```

Actual: four tests passed against production FastAPI on loopback port 51295 in
installed Chrome, with external requests blocked and `?offline=1`, at widths
320/375/1280. Keyboard Preview → Confirm enters the real receiver. Baseline is
20/20/5 minutes, zero drive gain, later goal missed. Cloudy home gives 20 extra
minutes; 23:25 return gives zero away minutes; 15-minute delay gives five.
Unknown access requires confirmation; missing clearance reports SIGHTLINE_UNKNOWN;
missing away evidence reports unknown. Reset restores baseline. Return restores
the seek position and keyboard focus. Invalid API version clears all results.
No horizontal overflow was measured within the walkthrough.

Limits: no field observations, travel safety or real permission verification.
Only the frozen ordered site pair is supported. Timing inputs are controlled
scenarios here; the shared timeline module supplies the calculation. Production
bundle reports the existing large-chunk advisory. No CSV or relative links added.

Review verification additionally anchors all three scenario minute values at the
start of each option summary, including both zero-minute away options at the
23:25 deadline. Return and global exit preserve nondefault frame 9. Global exit
clears results and resets shared sandbox constraints. Incompatible retained
content (wrong target with valid version) also produces no comparison. Unknown
access and clearance explicitly request confirmation in plain language.
