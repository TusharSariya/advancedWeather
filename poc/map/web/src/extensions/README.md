# Extension bridge v1

Synthetic local integration only; no observations or measured forecast skill.
The frozen v1 manifest loader, frame controller and routes remain unchanged.

Create `extensions/<key>/index.ts` with a default export satisfying `Extension`
from `../api`. Vite discovers each entry lazily; an import or activation failure
is isolated. Modules must register cleanup immediately after acquiring a resource.
No central registration edits are required. Export helper types/functions from
other files in the module folder to allow peer modules to consume them.

`activate(context)` runs once, independently of panel visibility. Put shared
models, scenario/selection subscriptions and layer registrations here, not inside
panel mounts. Return cleanup or call `onCleanup`. `subscribe` immediately supplies
a snapshot; `select` broadcasts changes to scene/scenario/source/site/target/cutoff.
Generation increments only for changed selection. The existing town controls feed
site selection; the original clock supplies frame status and committed valid UTC.
`validUTC` is null during loading/failure. Cutoff is separate from valid time.
Use `controls.clock` to change frames and `basemap.select` for core site navigation.
Do not pretend changing scene/source automatically replaces the frozen v1 renderer:
use a versioned adapter and your own layer, leaving the original demo available.

`panel({id,title,group,mount(host)})` adds a named option to native keyboard-accessible
navigation. Only one panel mounts at once; its returned cleanup runs on navigation.
Panel-local listeners belong in that cleanup. Activation-level models survive.
`openPanel(id)` supports cross-feature navigation. Kit/layout may style or relocate
`#extension-shell` and use these hooks without editing central wiring. The empty
shell is hidden. `layer({id,title,mount(context)})` activates independently and
returns a disposer; use basemap APIs and subscribe to `context.app` mapstate events
for map replacement. Layers own their MapLibre resources and restoration logic.
Use unique IDs and idempotent cleanup functions. No HTML from provider data is trusted.

`Adapter<T>` returns `{version:1, selection:{...requestedSelection}, data:T}`.
All selection keys must match before rendering. `LatestRequest` aborts prior work
and discards late success/rejection even when adapters ignore abort. Call dispose
on selection invalidation or unmount; validate domain payloads separately before
commit. Two deterministic adapter doubles and malformed envelope cases live in
`conformance.test.mjs`. No adapter performs provider requests.

Server modules use `server/extensions/<key>/__init__.py`, exporting `VERSION = 1`
and a FastAPI `router = APIRouter()`. Only GET/HEAD routes are accepted; routes
are prefixed `/api/extensions/v1/<key>` before the static catchall. Registry GET
`/api/extensions/v1` returns `{ "version": 1, "features": [] }` when none load.
Import failures do not disable the core server. Serve using the existing loopback
launcher. Modules must not perform side effects during import. Runtime route errors
remain local HTTP errors. Registry metadata describes available code, not coverage.

From repository root:

```sh
node --experimental-strip-types --test poc/map/web/src/extensions/conformance.test.mjs
npm --prefix poc/map/web run build
poc/map/server/.venv/bin/python -B -m unittest poc.map.server.test_server -v
node --experimental-strip-types --test poc/map/web/src/frames/controller.test.mjs
npx --prefix poc/map/web playwright test -c poc/map/e2e/playwright.config.ts
git diff --check
```

Initial checks: two adapter conformance tests passed; four original API tests
passed; build passed. All eight original served browser cases passed, including 320/375/1280 layouts,
fault recovery and stale completion. All seven original frame controller cases
passed. The synthetic registry test passed (valid module discovered, malformed
import isolated and write router rejected). These are computed fixture evidence, not field observations.
No CSV files changed and this document contains no relative hyperlinks.
Limitations: modules remain trusted local code, not a security sandbox. Domain
validation, cross-module business logic and map-layer restoration are module
responsibilities. Failed optional modules log diagnostics; the core stays usable.
