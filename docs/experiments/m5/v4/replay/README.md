# Integrated Avalon V4 offline replay

December 23, 2026 · [Issue #751](https://github.com/TusharSariya/advancedWeather/issues/751) · [Parent #739](https://github.com/TusharSariya/advancedWeather/issues/739) · [Final V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

The same-origin Trip API matched the synthetic opening benchmark and independently counted coverage in the retained WeatherNext 3 pin. At its recorded receipt, **36 of 64 members** supplied exact-union-compatible cloud inputs for both towns at both selected hours. **No real trip recommendation** followed. Directional event evidence remained unresolved across all four default physical hypotheses. The replay used the existing local records and installed dependencies with zero provider requests, provider bytes or spend.

## Science and source parity

| Check | Result |
|---|---|
| Opening fixture, actual Trip API | In the early opening Home passes and Drive fails. In the late opening the results reverse. Drive minus Home is [−1.08, +0.92] over unknown timing weights. The tie occurs at late weight 0.54. The stipulated [0.60, 0.80] weights narrow the margin to [+0.12, +0.52]. The lower margin falls below the 0.15 switch hurdle. The deterministic sampling-control exercise subtracts 0.1323937557, which removes the lead. |
| Synthetic stop, actual Trip API | Both hidden openings give identical actions for identical received histories. A received update continues, with 1.00 h total drive and 0.10 h stopped. Late, absent and uninformative updates return, with 0.40 h drive and 0.10 h stopped. Both fixed same-stop continuations and the 10-minute delayed departure remain comparison options. |
| Retained WeatherNext 3, native index versus Trip API | An independent count from the immutable SQLite query found all 1,024 decoded values across four fields, 64 members, two towns and leads 17–18 of the same complete revision. At complete receipt, 116/128 St. John's and 106/128 Whitbourne town-hours meet the exact union condition. The API reports 222 eligible and 34 incompatible frames and retains 28/64 paired missing mass. Incompatibility is conditional on the common-support and exact-union assumptions. |
| Too early, absent and expired | At initialization, the same retained revision yielded zero available values, all marked `late_parent`. A nonexistent revision yielded zero values, all marked `revision_not_indexed`. Existing engine tests exercise later band receipt, missing layers and absent event optics. The host refuses a synthetic expired pin before querying it, and a browser clock jump clears the retained coverage display. |
| Invalid inputs | Duplicate keys, location keys, Boolean or unknown versions, invalid timing or repeated hypotheses, query data, cross-origin requests and oversized bodies were rejected with the corresponding 400, 403 or 413 statuses. |

The opening API uses prescribed clearance and synthetic optics. It does not derive the opening from hourly cover or expose the benchmark's continuous duration as a measured observation. The scheduled Drive fixture uses minute 43, leaving only eight minutes in the late opening. The published opening oracle concerns recordings. Its timing parity does not transfer to fixed exposures. The engine tests exercise the separate subsecond ridge benchmark and distinguish a recording from a fixed exposure.

The 85 focused Python checks also exercised actual overlap, paths, event detection, world joining, margin, error and adaptive callables. They cover the overlap extrema against 11,801 independent LP vertices, moving tile survival, paired unknowns and regret, identical calibration with differing update value, policy commitment and rare fog. The analytic Ornstein–Uhlenbeck example and synthetic GOES flag literals are benchmark calculations. This Trip integration supplies no native GOES projection, DQF ingestion or validation against field observations.

## Browser and privacy

The V4 browser test exercises the actual local page and API at 1366 and 320 CSS pixels. It changes timing and outbound-cap settings, observes corresponding comparisons, checks expiry and confirms the map selection and Trip origin stay independent. Applying settings after a simulated device fix sends only observer settings. Exact synthetic coordinates are absent from intercepted request URLs and bodies. Local storage contains the versioned observer settings only, matching the POST payload. Session storage, cookies, IndexedDB and Cache Storage stay empty. Reload returns the device selection to the public preset.

All 14 serial browser checks passed for V4 Trip, the existing Trip preferences, recheck and reachability. All 15 Playwright checks passed for mocked device location and retained navigation on desktop and phone. In each retained desktop and phone replay, 20 cell-profile requests matched the checked source values for the public presets, a map point, and a synthetic device fix. Each run observed 146 loopback requests and zero outbound requests.

The API verifier forces SQLite `mode=ro&immutable=1`, requires checkpointed stores and checks observed store metadata after access. It blocks non-loopback Python connections and name resolution and reports aggregate diagnostics without locations, paths, revision IDs or forecast values. Browser tests block non-origin page requests and disable service workers. The test browser receives a synthetic fix and exercises no OS positioning service.

## Measurements

Fresh process, local cached dependencies, macOS arm64 with 24 GiB RAM. The API timing begins at the first in-process POST of the four-model browser settings and includes the handler and response serialization. The same app then serves three identical warm requests. OS file cache was uncontrolled. RSS is the Python process high-water mark. Byte counts are HTTP bodies, excluding headers, and the in-process requests use no socket.

| In-process API | Result |
|---|---:|
| First request | 442.62 ms |
| Repeat requests | 263.67–269.51 ms |
| Peak RSS | 123,109,376 bytes |
| Requests | 10 (four settings replays and six invalid requests) |
| Request / response bodies | 4,947 / 100,582 bytes |
| Provider requests / bytes | 0 / 0 |

Browser measurements go from navigation to the rendered initial Trip result and from applying updated settings to the rendered warm result. They use new contexts on a shared local server. Traffic covers the full test flow including reload and adjacent map resources.

| Browser width | Initial Trip | Apply settings | Loopback requests | Request / response bodies | External requests |
|---|---:|---:|---:|---:|---:|
| 1366 CSS px | 1,794 ms | 291 ms | 117 | 1,645 / 18,695,544 bytes | 0 |
| 320 CSS px | 1,769 ms | 296 ms | 117 | 1,645 / 18,695,544 bytes | 0 |

[#801's separate six fresh-process startup measurements](../startup/README.md) reach the Forecast time control within the eight-second gate with the checkpointed campaign. The shared Python server peaked at 679,559,168 bytes across the 29 browser checks. It exited after Ctrl+C with unchanged metadata for three immutable stores and zero blocked network attempts. These timings characterize this workstation and snapshot. They leave browser-process peak RSS, throughput under load and slower hardware unmeasured.

## Parent evidence

| Issue | Evidence |
|---|---|
| #740 | [Exact three-layer overlap and vertex validation](../overlap/README.md) |
| #741 | [Shared regional path alternatives and missing support](../paths/README.md) |
| #742 | [Operational windows, continuous timing and fixed exposures](../exposures/README.md) |
| #743 | [Event-specific timing, direction and detector response](../detection/README.md) |
| #744 | [Common worlds, identities and unknowns](../worlds/README.md) |
| #745 | [Paired utilities, uncertainty and switch conditions](../margins/README.md) |
| #746 | [Fixed-suite error control and abstention](../error/README.md) |
| #747 | [Same-stop comparison, qualifying histories and return burdens](../adaptive/README.md) |
| #748 | [Observer settings and legacy sensitivity](../settings/README.md) |
| #749 | [Trip host, retained replay and desktop and phone rendering](../trip/README.md) |
| #750 | [Published synthetic science fixtures](../benchmarks/README.md) |
| #777 | [Retained native cloud input contract and coverage](../cloud-inputs/README.md) |
| #794 | [Integrated V4 decision engine](../decision/README.md) |
| #801 | [Offline timeline startup and retained-response parity](../startup/README.md) |
| #810 | [Retained navigation and adjacent map replay regressions](../../../avalon/point-evidence/navigation/README.md) |

The fixtures establish functional parity within their stated assumptions. Live observing success, calibration, motion and fog validity, independent forecast skill, complete real route and stop permissions, directional radiometry and event evidence remain open. The required retained audit stops when the licensed pin is absent or expired. Synthetic fixture tests remain runnable after expiry.

## Reproduce locally

Use a checkpointed, unexpired retained bundle and the existing uv and browser dependencies. The [verifier](../../../../../poc/map/server/avalon/v4_replay.py) emits JSON aggregate results only. `--require-retained` makes a missing pin fatal. Without it the verifier allows the explicit unavailable result. Run from the repository root.

```sh
export PYTHONPATH=poc/map/server:.
export AVALON_CHECK_RETAINED=1 AVALON_RETAINED_MEMBER_CHECK=1
export PLAYWRIGHT_MODULE="$HOME/Projects/advancedWeather-M4/poc/map/web/node_modules/playwright-core/index.mjs"
export CHROMIUM_EXECUTABLE="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

offline() {
  uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
    --with numcodecs --with blosc2 --with eccodes --with google-crc32c "$@"
}

offline python -B -m poc.map.server.avalon.v4_replay --require-retained
offline python -B -m unittest discover -s poc/map/server/avalon -t . -p 'test_v4*.py' -v
offline python -B -m poc.map.server.avalon.v4_replay --serve 48751
```

With the server running, use the same environment and `offline` shell function in another terminal. Run the browser suites serially, then press Ctrl+C in the server terminal after both browser commands finish to print server peak RSS and verify store metadata.

```sh
BASE_URL=http://127.0.0.1:48751 offline node --test --test-concurrency=1 \
  poc/map/server/avalon/test_v4_trip_browser.mjs \
  poc/map/server/avalon/test_trip_view_browser.mjs \
  poc/map/server/avalon/test_recheck_view_browser.mjs \
  poc/map/server/avalon/test_reachability_browser.mjs
git diff --check
```

The real retained point-selection and mocked device-location suites use the same running server. With the existing Playwright Test modules linked at `poc/map/web/node_modules`, run:

```sh
AVALON_REPLAY_URL=http://127.0.0.1:48751 offline node \
  poc/map/web/node_modules/@playwright/test/cli.js test \
  --config poc/map/e2e/point-selection/playwright.config.ts --workers 1 \
  poc/map/e2e/overlay/device-location.spec.ts \
  poc/map/e2e/point-selection/retained.replay.ts
```

For an isolated dependency link, extract the same checkout with `git archive` into a temporary directory and symlink only its `poc/map/web/node_modules` to the installed modules. Use the test CLI and configuration paths in that temporary copy.
