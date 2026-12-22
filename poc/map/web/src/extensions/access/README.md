# Simulated full-visit access

Trip → Access & departure enters shared trip mode and consumes `timelineState`.
Every option is evaluated from arrival through departure after pack-up. The
baseline away visit is 01:15–03:15Z on January 10, displayed in America/St_Johns.
The full timeline observing opportunity is conservatively retained; this does
not optimize an earlier departure after the ten-minute goal. No real permission,
sightline, closure or weather is verified. Home uses its own assumed fixture.

`model.ts` exports `evaluateAccess(option, input)`, `fixture(site, cutoff,
validTime, scenario)`, `AccessInput`, `AccessResult` and `Scenario`. Consumers
receive option identity, state, stable reason codes, explicit UTC visit and
failed interval. Only `excluded` is a confirmed synthetic closure; all missing,
expired, late, unsupported or incomplete evidence requires confirmation.
`assumed` is never verified safety. Existing evidence cards disclose provenance,
release, receipt and cutoff separately. Map valid time is contextual metadata;
access coverage uses the complete visit instead. Closure affects only overlapping
visits. Access expiry is checked at the decision cutoff. Fixtures are not
observations. The panel unsubscribes on close and clears results outside trip mode.

From repository root:

```sh
npm ci --prefix poc/map/web
npm run build --prefix poc/map/web
node --loader ./poc/map/web/src/extensions/access/loader.mjs poc/map/web/src/extensions/access/model.test.mjs
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/scene/generate.py poc/map/scene/output
poc/map/server/.venv/bin/python -m uvicorn poc.map.server.app:create_app --factory --host 127.0.0.1 --port 49293
# Another terminal:
node poc/map/web/src/extensions/access/check.mjs
git diff --check
```

Expected and actual: model assertions pass; production build passes with existing
bundle-size warning. Closure excludes away while home stays assumed. Short
coverage identifies 03:05–03:15Z as unsupported pack-up time. Withheld, expired,
post-cutoff receipt and unknown sightline require confirmation. Unsupported
sites require confirmation. Browser assertions against the actual built app and
local API pass at 320/375/1280, with external network blocked: all seven scenarios,
keyboard entry, home preservation, mode exit clearing and no page overflow.
Initial test invocation failed resolving extensionless imports; the colocated
Node loader resolves these for model tests without modifying shared configuration.
No new links or CSV files need validation. No forecast skill or field access
validation is claimed. Shared timeline feasibility remains a separate constraint.
