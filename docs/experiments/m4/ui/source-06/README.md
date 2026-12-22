# Canadian ensemble UI (#503)

Checked 2026-12-22. Part of #455. Incremental spend USD 0; no provider
acquisition or external browser requests. Source information comes from the
[retained GEPS review](../../../source-geps/README.md) and
[alternatives qualification](../../alternatives/README.md).

Open Source catalogue → Inspect local catalogue → GEPS and REPS retirement
notice → Open source view. Inspect GEPS or REPS and choose total, low, middle
or high cloud. The view distinguishes each product, its unverified edition,
missing grid/cell, member count, horizon, units, spread and provenance. The
forecast-run control stays disabled. It never converts absent values to zero
or uses a retirement notice as a forecast. Active provider time is a labelled
reference only; the selected map package and hour remain unchanged.

The locally reviewed December 2026 notice plans REPS withdrawal in early
February 2028 and an expected 15 km GEPS grid. These remain dated plans, not
verified operational conditions. Earlier inventory audit history is preserved.

## Verification

```sh
npm ci --offline --prefix poc/map/web --no-audit --no-fund
npm run build --prefix poc/map/web
PYTHONPATH=poc/map/server python3 -B poc/map/run.py --port 49503
# In a second terminal, after the server reports ready:
node poc/map/e2e/m4/ui/source-06/check.mjs
git diff --check
```

Build passed with the existing chunk-size advisory. Browser checks passed at
320 and 1280 px: real catalogue navigation, native keyboard product selection,
cloud-field changes, missing-run disablement, switching products without stale
text, back navigation and clean remount, unchanged forecast package/hour,
no horizontal document overflow, zero external requests. Both towns remain
explicitly unqualified. No pending data request exists in this component;
missing input is its deterministic state. The initial test launch preceded
server readiness; rerunning after readiness passed. A native select keyboard
check was adjusted to platform-supported typeahead and Tab.

## Open acceptance and handoff

No qualified GEPS or REPS member payload or local serving contract exists here.
Real shared-hour member-count/native-cell agreement, versioned runs, cloud
spread, missing member masks and real map rendering remain **open**. This UI
cannot establish Canadian coverage, forecast skill or real-map acceptance.
No fixture is presented as provider evidence and no new server or ingestion
route was introduced. Local offline navigation verifies no repeat provider
calls but does not establish Canadian data-cache replay.

For #474: catalogue row 06 opens `m4-source-06`; this component only subscribes
to the provider clock and disposes on navigation. For #475: retain the real
Canadian member/grid comparison gate. Future authorized source work must
supply a product/version manifest, members, parameter and units, native grid,
shared UTC validity and complete receipt before enabling a run. Recheck dated
notice status through that source work; UI inspection itself performs no
refresh. Keep #503 open for those real evidence checks.

## Combined-check startup regression

The combined release review found a test race: the initial package baseline
could be empty while the retained catalogue was still loading. The test now
holds the local provider catalogue response until it observes disabled package
controls, then releases the unchanged response. It waits for nonempty, enabled
package/time controls and the ready native-frame status before capturing the
baseline. This exercises delayed local loading without fabricated provider
values. Catalogue summaries use keyboard Enter to avoid layout-shift clicks.

Three consecutive runs of the browser command above passed at both 320 and
1280 px (six cases), including unchanged package/time after navigation and zero
external requests. The launcher build and `git diff --check` passed. Only the
test and this report changed; the Canadian evidence gaps and #474/#475 handoff
remain as recorded above. No provider access or incremental spending occurred.
