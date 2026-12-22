# Newfoundland map POC

Synthetic weather only: no forecast skill, observing access or trip recommendation.
Tested prerequisites: Python 3.14.3, Node 26.5.0, npm with the committed lock,
Chrome 159.0.8154.113. Python and web dependencies are exact-pinned in their locks.
Installation needs package registries; subsequent offline checks need no providers.
From repository root:

```sh
python3.14 -m venv poc/map/server/.venv
poc/map/server/.venv/bin/python -m pip install -r poc/map/server/requirements.lock
npm ci --prefix poc/map/web
python3 poc/map/run.py
```

Real geography: http://127.0.0.1:8000/ sends viewport requests to OpenFreeMap.
Review [provider intake](web/README.md) before an authorized live session.
Offline option: http://127.0.0.1:8000/?offline=1 uses a source-free controlled
style, so it cannot establish geographic alignment. No GPS or private position
storage is used. Stop with Ctrl-C. Bind is loopback only; `--port 48320` changes it.
The launcher generates an absent scene, validates an existing scene, builds the
client, then replaces itself with the server. It never silently repairs corrupt
input. Missing dependencies, invalid files and occupied ports exit nonzero with
`Startup failed`. Use `--scene-dir PATH` for another generated scene. Restore
invalid fixture files deliberately with the generator before restarting.

## Reproduce verification

From repository root (Chrome must already be installed):

```sh
npx --prefix poc/map/web playwright test -c poc/map/e2e/playwright.config.ts
node --experimental-strip-types --test poc/map/web/src/frames/controller.test.mjs
poc/map/server/.venv/bin/python -B -m unittest poc.map.server.test_server -v
python3 -B -m unittest discover -s poc/map/scene -v
(cd poc/map/web && npx playwright test -c src/weather/browser.config.ts)
(cd poc/map/web && npx playwright test -c src/controls/browser.config.ts)
(cd poc/map/web && npm test)
git diff --check
```

The first command starts the built product and real API on 48320, with no reused
server, blocks every other browser origin and follows canonical frame URLs.
Fault tests intercept selected local responses; ordinary cases use real files.
Artifacts use a fresh temporary directory outside version control. Lower-level
suites supply independently indexed geographic/pixel checks and deterministic
render/load deadline faults. [Evidence and limits](../../docs/experiments/newfoundland-map/README.md).

## Complete M2 offline walkthrough

Use the [clean-start walkthrough and eight-demo evidence matrix](../../docs/experiments/m2-walkthrough/README.md)
for weather, sky, terrain, site comparison and the retained M1 trip handoff.
It separates the normal production product from the DEV-only lab and documents
M3 units, provenance and missing-evidence requirements. Its isolated integration
command is:

```sh
poc/map/web/node_modules/.bin/playwright test -c poc/map/e2e/m2/playwright.config.ts
```
