# M3.3 combined satellite trace (#357)

Evidence date: 2026-12-22. Tested base `2f9a8ca3fb249f29b9232f6ea3f5bcc228019bf4` plus these report/test files. Local simulations only; no measured forecast skill or calibrated probability claims. No design decisions changed.

The three child results are [scan indexing #375](../scans/README.md), [motion #376](../motion/README.md), and [satellite view #377](../satellite/README.md). The [combined trace](trace.json) is produced by [check.py](check.py), which executes the actual #377 model and compares its metadata selections with #375 at both public town anchors. The fixture-only adapter adds a rectangular footprint, channel, revision and quality conventions explicitly; it is not a production data connection. Motion runs against #376's separate registered artificial grid, never against the UI schematic.

At December 22 22:00 America/St_Johns (December 23 01:30 UTC), the earlier scan ends 01:20, is completely received 01:24 and is ten minutes old. Issue/release remains unknown. The scan ending 01:25 cannot appear until complete receipt at 01:33.

| Combined case | Expected and observed |
| --- | --- |
| 22:00 earlier | Both selectors choose earlier at both town anchors |
| 22:00 earlier removed | No eligible observation; overhead/direction and motion unavailable |
| 22:02 delayed not received | Earlier remains, age 12 minutes |
| 22:03 delayed received | Delayed selected, age 8 minutes |
| 22:21 expired | No displayed observation; stale pixels cleared |
| Overhead / 10° view | Illustrative overhead cloudy cell; direction withheld for unknown height/registration |
| Separate motion control | +2 east cells, 600 seconds, 16 support pixels; overhead maps (2,3) to (0,3); assumed 1 km height gives 5.671282 km east range at 10° |
| Missing/late motion input | Missing scan or not-yet-available reason; no directional coordinates from withheld motion |

The [browser test](combined.spec.ts) runs the real production panel at widths 320 and 1280, switches through earlier, gap, delayed, expired and earlier again, and asserts the selected synthetic forecast validity and displayed forecast run/validity never change. It checks overhead and low-elevation explanations in each eligible state, gap clearing, and toggle restoration to the selected 70% raw cloud fixture. Run stays 00:30 UTC; selected validity stays 03:30 UTC. These assertions concern the laboratory clock; the panel has no provider-clock integration.

Compared with the [M2 walkthrough baseline](../../m2-walkthrough/README.md), this adds explicit observation acquisition, receipt, age and abstention alongside an independently selected forecast validity. M2's original synthetic trip results and forecast percentages are retained baseline evidence, not remeasured skill. The existing [#24 geometry diagnostic](../../24-satellite-alignment/README.md) supplies only illustrative directional geometry. No retained native GOES provider evidence is introduced. Native navigation, imagery, product quality, height retrieval and real coverage remain unresolved and deferred to #403; skill evaluation remains outside this experiment. A valid synthetic displacement does not establish a real cloudy sightline or improve an observing outcome.

## Reproduce offline

From repository root, with Node supporting type stripping, Python 3.14+, uv, installed Chrome and populated package caches:

```sh
npm ci --offline --prefix poc/map/web
python3.14 -m venv poc/map/server/.venv
uv pip install --offline --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B docs/experiments/m3/phase-3/check.py > /tmp/m3-phase-3-trace.json
cmp docs/experiments/m3/phase-3/trace.json /tmp/m3-phase-3-trace.json
PYTHONPATH=poc/map/server python3 -B -m unittest discover -s poc/map/server/m3/scans -v
PYTHONPATH=poc/map/server python3 -B -m unittest discover -s poc/map/server/m3/motion -v
poc/map/web/node_modules/.bin/playwright test -c docs/experiments/m3/phase-3/playwright.config.ts
git diff --check
```

Actual results: combined trace assertions passed; scan suite 4/4, motion suite 3/3, browser suite 2/2 passed. Production build succeeded with the existing large-chunk advisory. Browser routing denies all non-loopback requests, and `offline=1` is mandatory. Dependency setup used offline caches. No external downloads, billable reads, spend, refresh jobs or deployment. Synthetic trace/test metadata retained in git indefinitely; disposable browser artifacts go to `/tmp/advanced-weather-357-results`. No CSV changed. Relative report links and whitespace checks passed.
