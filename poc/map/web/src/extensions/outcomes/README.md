# Time gained and missed

Trip → Time gained and missed is registered in the real map application. It loads
retained M1 through the production replay API and uses `timelineState(app)` and
`replayMode(context)`. Edit shared timeline opens that existing panel; sandbox
edits persist across panel switches. Closing aborts loading and removes subscriptions.
No map valid time, M1 fixture or provider data is changed.

`model.ts` exports `explain(inputs, counterfactual)` for #295/#299. Inputs are the
shared timeline Inputs; counterfactual is baseline, home-cloudy or unobserved.
Rows expose id, usableMinutes, extraMinutes, travelMinutes, nullable success and
binding. Unknown alternatives retain null minutes and success. Travel includes
150 round-trip minutes plus outbound sandbox delay. `pairedCounts(replay)` sums
the retained #34 scenario weights independently, preserving unknown labels and
rejecting invalid weights or absent independence evidence. Counts never change
with deterministic sandbox edits. The #15 64-member ensemble is separate; no
calibrated odds or pooled denominator is produced.

## Reproduce from repository root

```sh
npm ci --prefix poc/map/web
npm run build --prefix poc/map/web
node poc/map/web/src/extensions/outcomes/model.test.mjs
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/scene/generate.py poc/map/scene/output
poc/map/server/.venv/bin/python -m uvicorn poc.map.server.app:create_app --factory --host 127.0.0.1 --port 49294
# Separate terminal:
node poc/map/web/src/extensions/outcomes/check.mjs
git diff --check
```

Expected and actual: build passes with existing large-bundle warning. Model
assertions pass: extra minutes 0/0/-15, immediate trip gains 20 when only home
loses the gap, unobserved away is unknown, delayed trip loses its gap, negative
setup rejects. Retained rows reproduce 43 joint successes, 24 rescues, 9 losses,
24 joint failures, total weight 100. Unknown paired label remains unknown;
non-numeric weight rejects.

Real built app and production API pass offline at 320/375/1280 CSS pixels with
external network blocked. Checks exercise counterfactual selection, unknown text,
paired counts, keyboard Enter on the timeline navigation button, shared setup
changes, panel remount and no page horizontal overflow. A separately injected
503 verifies an empty result area with an explicit unavailable state. Native
select arrow-key automation did not change selection in headless macOS Chrome;
selectOption verifies its change handler. Manual platform picker navigation is
not claimed as tested. No screenshots or field validation are claimed.

All evidence is simulated/computed. The stipulated clear interval is independent
of ensemble fractions; site access, weather and travel are not measured. Binding
explanations assume the fixed twenty-minute clear gap from the shared timeline.
There are no new CSV files or relative documentation links to validate.
