# M2 integrated walkthrough and M3 handoff

Version under test: base `8be2848e60b89f2fa88e9330450668a47c030b31` plus
#303's test and documentation changes. This report uses synthetic inputs and
retained computed evidence, not field observations or measured forecast skill.
No live provider traffic is required or authorized by these commands.
The reference evening is 9 January 2027 20:30 through 10 January 01:00 in
America/St_Johns. Initial cutoff is January 10 00:00Z; frame 6 is 01:30Z
(22:00 local), and frame 14 is 03:30Z (midnight local).

## Clean start and reviewer walkthrough

From a fresh checkout of the reviewed commit, with Python 3.14, Node 26, uv,
npm and installed Chrome:

```sh
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
npm ci --prefix poc/map/web
python3 -B poc/map/scene/generate.py poc/map/scene/output
python3 poc/map/run.py --port 8000
```

Dependency installation contacts package registries; subsequent verification
uses local fixtures. Leave the server running. Open
<http://127.0.0.1:8000/?offline=1> for the normal production product.
Never omit `offline=1` in this walkthrough. The launcher validates fixtures,
builds production assets and serves the actual API. It refuses invalid scenes
and occupied ports; do not reuse another checkout's server.

1. In Explorer panel choose Display → Night display; try Dark then Red light.
2. Choose Weather → Compare weather, inspect St. John's and Whitbourne,
   cloud, fog and wind. At frame 6 the two scenarios differ by 50 percentage
   points at St. John's. This is a synthetic scenario difference.
3. Choose Sky → Sky event demonstration. Inspect Jupiter, then the explicitly
   invented alternate target; return to Jupiter. Rise/Set move the shared clock.
4. Choose Terrain → Terrain comparison demo. Inspect the retained angular evidence
   and synthetic height example. Actual local clearance remains unknown.
5. Choose Sites → Sites to trip; add St. John's and Whitbourne. Frame 6 compares
   80% with 20%. Select frame 14 to cross local midnight. The join remains UTC.
6. Preview trip switch, then Confirm. Keyboard Enter activates Preview, Tab
   moves from Cancel to Confirm, Enter enters the retained M1 replay. Baseline
   home/leave-now/leave-later outcomes are 20/20/5 minutes. Choose delay: away
   becomes five minutes. Reset trip restores baseline. Return to map restores
   the selected time and Preview focus.
7. For the lab, keep the API on 8000 and run the following in another terminal:

```sh
npm run dev --prefix poc/map/web -- --port 49303 --strictPort
```

Open <http://127.0.0.1:49303/?offline=1&lab=1>. Lab → Combined simulation walkthrough,
choose delay, Step twice, Reset and repeat. These are deterministic fault
experiments. Combined simulation walkthrough is absent without `lab=1`; DEV is required. The separate opt-in Simulated transport faults panel can still be present. Normal production
must not be represented as running the development lab.
8. In DEV at phone width, red mode and Sites comparison frame 14, use browser
   console `window.basemap.fail()`. Text remains 0%/70%, valid time stays at
   local midnight. Retry map restores the source-free map at the same time.
   This hook is DEV-only, and a source-free map proves no geographic alignment.

Stop both manual servers with Ctrl-C before automated tests:

```sh
poc/map/web/node_modules/.bin/playwright test -c poc/map/e2e/m2/playwright.config.ts
node --experimental-strip-types --test poc/map/e2e/m2/adapter.test.mjs
node --experimental-strip-types --test poc/map/web/src/extensions/conformance.test.mjs
git diff --check
```

The suite owns API port 8000 and DEV port 49303, refuses reused servers, uses
installed Chrome, and writes browser artifacts to a fresh system temporary
folder. Its `.walk.ts` names avoid discovery by the original #256 suite.
The cross-view test attaches a network JSON log with allowed local requests
and denied external requests. Route interception is browser-level evidence,
not an operating-system firewall or proof about dependency installation.

## Eight-demo verification map

| Demo | Reviewed implementation/evidence | Integrated check |
|---|---|---|
| #249 island map | [PR310](https://github.com/TusharSariya/advancedWeather/pull/310), [original evidence](../newfoundland-map/README.md) | actual local core API and 80%/20% readings; original live geography evidence remains separate |
| #257 weather | [PR339](https://github.com/TusharSariya/advancedWeather/pull/339), [weather](../../../poc/map/web/src/extensions/weatherdemo/README.md) | 50 pp scenario difference |
| #258 sky | [PR331](https://github.com/TusharSariya/advancedWeather/pull/331), [sky](../../../poc/map/web/src/extensions/skydemo/README.md) | Jupiter and invented alternate target |
| #259 terrain | [PR340](https://github.com/TusharSariya/advancedWeather/pull/340), [terrain](../../../poc/map/web/src/extensions/terraindemo/README.md) | 95.842 degree bearing, 5.711 degree synthetic angle, actual clearance unknown |
| #260 sites | [PR347](https://github.com/TusharSariya/advancedWeather/pull/347), [sites](../../../poc/map/web/src/extensions/sitedemo/README.md) | comparison across midnight, 60 pp at frame 6, 0%/70% at frame 14 |
| #261 trip | [PR348](https://github.com/TusharSariya/advancedWeather/pull/348), [trip](../../../poc/map/web/src/extensions/tripdemo/README.md) | keyboard Preview/Confirm, baseline, delay/reset/return, incompatible target clears results |
| #262 laboratory | [PR350](https://github.com/TusharSariya/advancedWeather/pull/350), [lab](../../../poc/map/web/src/extensions/labdemo/README.md) | delay repeated trace and reset; deeper pending-response/Escape checks remain in component suite |
| #263 complete product | [PR311](https://github.com/TusharSariya/advancedWeather/pull/311), [PR313](https://github.com/TusharSariya/advancedWeather/pull/313), [PR317](https://github.com/TusharSariya/advancedWeather/pull/317), [PR323](https://github.com/TusharSariya/advancedWeather/pull/323), [PR346](https://github.com/TusharSariya/advancedWeather/pull/346), [PR351](https://github.com/TusharSariya/advancedWeather/pull/351), [PR352](https://github.com/TusharSariya/advancedWeather/pull/352), and #303 | independent production/DEV runs; dark/red display, malformed module isolation, alternate adapter, clean setup and M3 contract |

Prior [#352 accessibility evidence](../../../poc/map/web/src/extensions/a11y/README.md)
records 29 views, six matching PNGs, no recorded focus-return defects or unnamed
controls, and two caught mutations. Screen-reader evaluation and full contrast
audit remain unmeasured. Prior [#351 performance evidence](../../../poc/map/web/src/extensions/perf/README.md)
records 110 samples per mode: original p50/p95 30.6/34.1 ms and 3.000 MiB;
expanded 58.0/60.1 ms and 4.125 MiB. Both pass the 250 ms gate; expanded p95
increases 26.0 ms. This is warm component/cache measurement, not GPU latency,
whole-shell cleanup, provider variability or a claim of zero requests. These
are linked prior measurements, not remeasured performance by #303.


The separate [original #256 geography evidence](../newfoundland-map/README.md)
preserves its original scope and dates. These offline tests do not repeat or
extend the previously authorized live geographic smoke test.

## M3 adapter evidence contract

M3 must supply versioned envelopes with full scene/scenario/source/site/target,
cutoff, valid UTC, frameStatus and generation identity. Reject mismatched versions, identity,
invalid values and stale responses. Preserve ensemble member identity across
sites and time. Release, actual availability and valid time are separate UTC
fields; display uses America/St_Johns. Historical decisions may only consume
records actually available by cutoff. Preserve unknown independently of false,
zero, empty and unavailable; provide reasons, coverage and freshness.

| Domain | Required values and units | Provenance and missing evidence |
|---|---|---|
| Weather | cloud total/low/mid/high %, fog flag with validity, east/north wind m/s, level altitude m, grid geometry and CRS | source release, actual receipt, valid UTC, member/scenario, masks, grid resolution, immutable object/hash; no overlapping-layer cloud sum; no out-of-coverage nearest-town substitution |
| Sky | target ID, azimuth and altitude degrees, track/event UTC, Sun/Moon angles degrees | catalogue/ephemeris/version, coordinate and refraction conventions, exact samples/event brackets; unsupported target/time is unknown |
| Terrain | elevation and instrument height m, bearing/horizon/margin degrees, obstacle heights m | DEM/profile source/date/resolution, vertical datum and height compatibility, angular brackets, local obstacles and missing sectors; computed terrain clearance is not verified local sightline |
| Sites | stable ID, coordinates in declared CRS, supported coverage, target/time identity | public or redacted locations, coordinate provenance; unknown access and restrictions remain explicit |
| Trip | setup/travel/return/delay minutes, option windows UTC, usable minutes, outcome evidence | route assumptions, permission/access confirmation, latest return, same future window, evidence IDs and receipt times; unknown observations cannot become successful observing minutes |

No percentages of success, forecast accuracy, safe travel, permission, observed
sky quality or improved instrument resolution follow from these fixtures.
M3 still needs provider rights/intake, live source coverage and actual-availability
history. Measured calibration, held-out evaluation dates, sample counts and real
observation labels remain M4 evaluation work. Missing prerequisites are blockers, not simulated validation.

Exact field IDs for the M3 mapping are `cloud_low`, `cloud_middle`, `cloud_high`,
`cloud_total` (%); `fog` and `smoke` (flag); `visibility` (km);
`temperature`, `dew_point` (°C); `relative_humidity` (%);
`precipitation` (mm/h); `wind_east`, `wind_north` (m/s);
`transparency` (index 0–1); `seeing` (arcsec); `aerosol_optical_depth`
(dimensionless, unit `1`). Current synthetic levels are 0/100/500/1500 m AGL.
Each field needs independent validity, not a shared all-fields success flag.

The initial desktop run found that the expanded comparison panel could intercept
pointer clicks on Retry map. [PR353](https://github.com/TusharSariya/advancedWeather/pull/353)
corrected #267's status layout. The final suite uses ordinary unforced pointer
clicks at all three widths on the corrected base, without closing the panel.

## Recorded #303 checks

On 2026-12-21 the clean dependency setup above succeeded, the integrated suite
passed 10/10 tests in 16.1 seconds on the corrected base, and the local cloud adapter plus existing
conformance tests passed 3/3. All three cross-view network attachments recorded
zero attempted external requests; allowed requests reached only the DEV origin
whose API proxy served the real local server. The deliberately malformed light
module was intercepted exactly once per cross-view test and emitted the expected
optional-extension rejection; core readings remained 80%/20%. The version-2
alternate adapter was rejected and a late zero sample could not overwrite the
newer missing sample. Incompatible retained target cleared trip articles.
Expected and actual pointer recovery at all three widths preserved frame 14 and 0%/70%.
The desktop journey used Tab to Explorer, native keyboard selection of Sites to
trip, and Tab/Enter to add both towns before Preview/Confirm. The lab asserted
leave-now specifically changed from 20 to 5 minutes and produced identical
traces after reset.
The build emitted its existing large-chunk advisory. Relative Markdown links
and `git diff --check` passed; no CSV files or dependency locks changed.
