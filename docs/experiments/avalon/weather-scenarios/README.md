# Avalon weather scenario replay

[Issue #725](https://github.com/TusharSariya/advancedWeather/issues/725) · 2026-12-23 UTC

In Avalon, open **Compare → Compare forecast scenarios**, select evidence, and run the local replay. WeatherNext 3 shows its available-member count and ensemble mean when every member has a value. HRDPS shows its deterministic total cloud. The separate app calculation reports clear, above-threshold and missing weight per hour and across each town’s whole window. Clear means total cloud at or below 25%. The model difference is the absolute difference in conditional clear weights on complete shared support.

The [#723 input manifest](inputs/README.md) pins the records available by the decision cutoff. The [#724 path calculation](mixture/README.md) keeps one identity per provider, model, run, revision and track across time and both towns. Its scenario ID encodes that identity and stays stable under map layer overrides and private device moves. WeatherNext 3 and HRDPS are assumed to be two equally weighted families. A mask retains its path weight. If only one model has eligible paths it gets full weight. If there are only summary statistics, the panel retains the original statistic and withholds the member comparison. These weights describe thresholded total-cloud scenarios. Trip success, physical directional cloud and calibration require their own evidence.

## Simulation and retained evidence

| Evidence | Expected and observed |
| --- | --- |
| [Two-member fixture](mixture/synthetic-cloud.json) | Two 25% WeatherNext 3 members and one 50% deterministic path. Switching Wind from WeatherNext 3 to HRDPS changed the map frame request and left the full frozen cloud response identical. Whitbourne’s second hour carried 25% missing weight. |
| Summary-only simulation | The first mean was displayed as 52.5% cloud cover. There were zero paths. The means use both invented values per hour before masking. |
| B04 and WeatherNext 3 projections | Both towns had all 64 member values and one deterministic value at 01:00–03:00 UTC, or 21:30–23:30 Newfoundland time on December 22. All 65 paths were eligible by the 23:33 UTC cutoff. Both models put zero weight on clear at each audited site-hour. Simulated expiry yielded neither source. |
| Original #462 comparison window | The immutable [#724 crop and raw-key audit](mixture/README.md#retained-coverage-audit) verified the 00:00–02:00 UTC crop at both towns and absent raw TCDC keys. Only 01:00 and 02:00 UTC align with WeatherNext 3 members. Avalon displays the unmatched 00:00 UTC hour and the 03:00 UTC hour outside #462. |

The [redacted trace](trace.json) records coverage and weights. The scenario route reads immutable, query-only SQLite. Each B04 projection uses the existing parent identity check. Its comparison revision pins the ordered projection and parent digests for the fixed leads. The WeatherNext 3 projection pins its native parent digests, 64 member indices and hourly leads. Its crop uses different cell indices from native member replay. The API exposes the two public town cells and each model’s grid identity. It keeps the native values and units beside the normalized cloud fractions, returns run, receipt, expiry and UTC valid bounds, and preserves masks and missing slots. Provider publication time remains unknown for both sources. The browser converts each instant using America/St_Johns. Each map layer retains its own model attribution. Exact device fixes stay in browser memory.

## Offline rerun

From the repository root, with the dependencies in the local uv cache:

```sh
export PYTHONPATH=poc/map/server
export SCENARIO_RETAINED=1
uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest avalon.test_weather_scenarios avalon.test_scenario_inputs \
  avalon.test_scenario_paths -v
uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.app --port 49725
```

With the local server running, from a separate terminal:

```sh
export PLAYWRIGHT_MODULE="$PWD/../advancedWeather-M4/poc/map/web/node_modules/playwright-core/index.mjs"
export BASE_URL=http://127.0.0.1:49725
export SCENARIO_RETAINED=1
node poc/map/server/avalon/test_weather_scenarios.mjs
```

Expected and observed 20 Python passes and two browser passes on desktop and emulated phone. The browser checked keyboard activation, focus restoration, path disclosure, the Wind override, source and time labels, the summary-only case, and navigation to Trip. External requests were blocked and none were attempted. Simulated device coordinates were absent from requests. The retained flag requires the approved local cache before original expiry. Omit it for the portable fixture checks and browser checks that do not require a retained value. The scenario route never writes, fetches replacements, or changes retention. Provider requests, acquired bytes and spend were zero. The existing directional Sky and Trip browser test and the original and expanded member-replay browser test also passed on both viewport sizes using the same server.

## Open checks and research

The [#462 original run](../../m4/hrdps/README.md) still has unavailable original raw TCDC keys, quarantined APCP024, absent APCP025/026, and unqualified visibility or fog fields. The older crop and the later B04 projections cannot fill those records. HRDPS cloud sublayers are unavailable, and matching humidity meanings, wind sampling conventions and masks remains open. The historical Avalon 22:00 UTC map anchor predates B04 availability and cannot qualify this comparison. More dates and locations, observed reliability, held-out skill, calibrated trip outcomes, family-weight sensitivity and cloud timing perturbations remain open.
