# Avalon point evidence replay

Refs #707, part of #691. The inspector uses [bounded point lookup](lookup/README.md), [terrain](terrain/README.md), [satellite](satellite/README.md) and [lighting](lighting/README.md). The spatial selection and the observation and cutoff clocks stay in the browser. The adapters separately qualify static terrain, the requested GOES scan and dated upward-radiance context around the same pin.

## Component checks

Run from the repository root with an existing Node installation.

```sh
node --test poc/map/server/avalon/test_point_inspector.mjs
```

Three tests passed. The browser-side terrain projection agreed with local offline PROJ coordinates within 1 µm at three public points. This checks implementation agreement for the nominal WGS84-to-EPSG:3979 operation, with field position and datum accuracy unresolved. A simulated terrain pixel preserved separate 18 m and 20 m heights and cleared on crop exit. The committed retained GOES sample yielded 241.410 K at the St. John’s C13 apparent centre, unavailable at Whitbourne, and unavailable before C13 receipt. Simulated daily lighting returned the eligible source mean and no qualified snow pair. A delayed, superseded read stayed cleared, verified bytes expired at the stored expiry, and the tile loader received bounded tile IDs and abort signals.

Ground and surface height, apparent cloud pixels and upward radiance inform different parts of a decision. The replay leaves physical visibility, access, actual observer height, cloud parallax error and glare unresolved. M5.5 receives the raw support and explicit gaps with no trip recommendation or calibrated observing probability.

## Retained replay

The inspector opens from **More → Point evidence** and uses the selected Avalon map pin. The GOES scan clock is separate from the forecast timeline. Its default observation request is 2026-12-21 16:04 UTC (12:34 NST). The default decision cutoff is 2026-12-22 19:00 UTC. Only the dated GOES observations join the requested scan. The static DEMs and the dated lighting products use their own retained support and each source's receipt gate.

| Expected at the public selection | Observed from cache through API and browser |
| --- | --- |
| Whitbourne separates native DTM and DSM | HRDEM row 200, column 200, 67.67196655273438 m ground and 69.50826263427734 m surface, both in CGVD2013. Browser rounded to 67.672 and 69.508 m. |
| Whitbourne satellite unavailable | C13 outside the bounded St. John's ABI sample. No alternate-town pixel appeared. |
| Whitbourne lighting stays dated, with no qualified snow pair | Northeast (45° ±45°) 0–2 km means were 0.545 daily, 1.659 monthly and 1.192 annual, in nW/sr/cm². The panel displayed represented, eligible, masked/excluded and unrepresented areas. March 16 MODIS and January 1 Black Marble gave an unmatched-date reason and no qualified snow pair. |
| Keyboard-picked point outside the Whitbourne fine crop clears both fine values | Browser immediately removed both Whitbourne heights. The HRDEM row showed outside retained coverage. MRDEM has a separately labelled coarse row where qualified. |
| St. John's C13 qualifies under the default clocks | 241.410 K, DQF 0, native row 531 and column 3470. Source scan and receipt displayed in Newfoundland local time. |
| Cutoff before C13 receipt clears the C13 value | Setting cutoff to 2026-12-22 15:21:29 UTC cleared the display before submission, then showed receipt after cutoff. No earlier or later image replaced it. |
| Keyboard use and selection privacy | Chrome checks passed at 1280 and 390 CSS pixels with external requests blocked. More, dialog focus, Escape, keyboard picking and clock edits worked. Closing and reopening during a held manifest request made one manifest request and left edited fields pending until Apply. Tested a simulated device selection and observed no coordinates in URLs or bodies. Only fixed loopback manifest and tile IDs were sent, 26 requests on desktop and 25 on phone. |

The pack builder reads the [#470 terrain-derived records and original parents](../../m4/terrain/README.md) and keeps the native DTM/DSM values, affine, independent masks and crop-relative indices. The [C13, ACM and HT point grids](satellite/README.md) come from the checked-in small decoded evidence with each original GOES object digest and current expiry verified against the permitted cache. The [lighting](lighting/README.md) pack preserves the original 49 × 49 native footprints, daily quality/cloud/snow flags and composite coverage. Neither native grids nor residual private positions are added to version control. The 41 disposable tiles are indexed by product and footprint and hashed. The loopback API checks expiry, tile ID and digest before serving a tile. The browser independently verifies the matching tile hash, bounds, receipt and masks. The transport record uses static timing for local tile access with conservative millisecond receipt and expiry gates. The GOES adapter checks the dated native scan interval and original higher-precision timestamps. The first GOES provider release remains unknown.

### Offline rerun

From the repository root, use the current permitted local cache and an existing Node, Python and Chrome installation. The temporary pack is private and can be removed after the replay. It retains source expiry and does not acquire replacement records. A missing configured pack reports local evidence unavailable.

```sh
point_replay_tmp=$(mktemp -d)
PYTHONPATH=poc/map/server python3 -B docs/experiments/avalon/point-evidence/pack.py "$point_replay_tmp/pack"
AVALON_POINT_EVIDENCE_DIR="$point_replay_tmp/pack" \
  uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m uvicorn poc.map.server.app:create_app --factory --host 127.0.0.1 --port 49707
```

In a second terminal, pass the path to the already installed Playwright Core module.

```sh
AVALON_POINT_TEST_URL=http://127.0.0.1:49707 \
  PLAYWRIGHT_MODULE=../advancedWeather-M4/poc/map/web/node_modules/playwright-core/index.mjs \
  node --test poc/map/server/avalon/test_point_inspector_browser.mjs
uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest poc.map.server.avalon.test_point_inspector_routes \
  poc.map.server.avalon.test_integration poc.map.server.avalon.test_display
node --test poc/map/server/avalon/test_{point_inspector,point_evidence,terrain_samples,satellite_samples,lighting_samples}.mjs
git diff --check
```

The retained browser suite passed at both widths. The seven focused Python checks passed. With `PYTHONPATH=poc/map/server`, full Avalon Python discovery ran 227 checks with five skipped. The eight repository preflight tests passed. The fixture/adapter suite passed 25 checks and skipped three opt-in standalone retained or browser cases. SHA-256 of the campaign SQLite file was unchanged across pack extraction. No provider requests, downloaded provider bytes, production cache writes, or additional spending occurred.

### Handoff and limits

Crop polygon edges use short WGS84 corner segments for tile lookup. Points on or near internal tile seams can remain unknown. The terrain adapter checks containment again in the native projected pixel. The browser catalogue tolerates expired individual tiles and never extends their expiry. The disposable pack reflects cache rights and digests at its build time and should be rebuilt from the original cache for each replay session.

The browser evidence changed source availability as the pin and cutoff moved. It did not change the one-model-per-weather-layer selection or establish a trip outcome. Terrain angular clearance, field ground truth and survey accuracy remain open. GOES is an apparent footprint with unresolved parallax bounds, hidden lower layers, and no independent image registration. The dated lighting sector uses the nominal pin and does not propagate position error. A same-date qualified radiance/snow pair, current local glare and ground-measured sky brightness remain open. M5.5 receives the selected source support and these limits.
