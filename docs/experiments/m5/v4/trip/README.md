# Avalon Trip v4 replay

[#749](https://github.com/TusharSariya/advancedWeather/issues/749) adds a pinned two-town v4 replay at the top of Trip. The map pin, forecast scrubber and Trip origin have independent controls. The existing v3 comparison, recheck and reachability views remain available below. This work used local records and synthetic scenarios with zero external requests or spend.

## Evidence

| Case | Default result |
|---|---|
| Invented early or late opening, timing weight unknown | Drive minus home **[−1.08, +0.92]** quality units. No clear winner. Home meets the ten-minute goal in the early opening and the drive meets it in the late opening. The same hourly values are consistent with both paths. |
| Invented late-opening weight **[0.60, 0.80]** | Drive minus home **[+0.12, +0.52]**. Drive leads conditionally against home. Its lower margin falls below the **0.15** switch hurdle. The tie is at late weight **0.54**. |
| Fixed-suite error control | Four directed comparisons at the two weight vertices, 500 rows and alpha 0.05 yield a **0.1324** simultaneous deduction. The adjusted low margin falls below zero and the result abstains. The rows use the calculated vertex payoffs. This deterministic exercise of the sampling guard establishes no actual sampling uncertainty or forecast skill. |
| Invented delayed departure and stop replay | Both openings reuse the same received, late, absent and uninformative branches. The received update continues at **1.0 h** round-trip driving and **0.10 h** stopped. Each fallback returns at **0.40 h** driving and **0.10 h** stopped. The fixed delayed departure charges **10 minutes** of waiting. The policy is compared with staying, driving, delaying and both fixed continuations at the same stop. |
| Retained WeatherNext 3 | At complete receipt of the unique full retained pin, leads 17–18 support both towns at both hours for **36/64** members under the exact common-area union hypothesis. The remaining **28/64** retain their paired missing mass. There are **222** eligible and **34** incompatible town-hour frames under that hypothesis. Directional event outcomes are unresolved at default settings and the real trip remains unresolved for all settings. |
| Settings and input admission | The browser clears superseded results before another computation. Observing mode, uninterrupted duration, outbound cap, prices, switch hurdle and physical hypotheses are reapplied to the relevant libraries. Requests with unknown keys, location inputs, invalid versions, duplicate keys, query strings, cross-origin headers or oversized bodies are rejected. The host withholds expired native inputs and the browser clears an already displayed snapshot at expiry. |

The stop clock is 01:09–01:15 UTC. The approach takes 12 minutes and the onward leg takes 18 minutes, arriving before the Whitbourne session. The return leg takes 30 minutes after that session. Direct fallback takes 12 minutes, reaches home at 01:27 UTC and ends the outing. The example uses a complete simulated return and setup schedule. Real road access, stop legality and the candidate site's access are unresolved. Both openings and all four history conditions have equal synthetic weights. Identical received history gives the same action in both openings.

## Integration handoff for #751

- The [same-origin Trip endpoint](../../../../../poc/map/server/avalon/routes.py) accepts a POST at /avalon/trip-v4. The body is the exact version-1 [settings](../../../../../poc/map/server/avalon/v4_settings.mjs) object. It contains observer choices only. The JSON response contains opening, adaptive and retained sections. The server joins in UTC and the browser displays dated times in America/St_Johns.
- The prescribed opening fixture supplies bounded clearance segments, dated event geometry, qualified synthetic visual optics and exposures to [#794](../decision/README.md). Its timing alternatives are independent of the retained path model selectors. The opening section carries the unknown-weight, conditional-weight and sampling-control results. The initial demonstration uses drive price 0.08 per round-trip hour and hurdle 0.15. Removing prices exposes the trade-off frontier. The legacy cloud-power sensitivity belongs to the earlier comparison.
- The adaptive section first scores the originals on each synthetic path. The [#747 evaluator](../../../../../poc/map/server/avalon/v4_adaptive.py) joins those qualities with cutoff-qualified history, return feasibility and branch burdens. The host passes each selected outcome and burden, including shared unknowns where applicable, into #794. The same-stop alternatives share the adaptive policy's approach and stopped time. A received update can continue only if the outbound cap fits both legs.
- The retained replay opens the private index read-only, selects its unique complete 360-lead revision, and pins that revision and usable receipt. The [native adapter](../cloud-inputs/README.md) supplies fields at leads 17–18 and retains member identities and masses. The selected path hypotheses provide conditional vertical-column simulations. The response omits the revision, provider arrays, private storage identifiers and coordinates. Directional opacity, event geometry, radiometry and actual trip plans remain gaps. Provider aggregates measure coverage.

## Offline rerun

Use the existing local environment and retained index. The retained check is opt-in because the permitted snapshot can expire. The stale and absent cases remain reproducible without it.

```sh
export PYTHONPATH=poc/map/server:.
uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.app --port 8789
```

Set PLAYWRIGHT_MODULE to the existing Playwright Core entry point and CHROMIUM_EXECUTABLE to the local Chromium or Chrome executable.

```sh
export PYTHONPATH=poc/map/server:.
AVALON_CHECK_RETAINED=1 uv run --offline --with fastapi --with httpx --with numpy \
  --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest poc.map.server.avalon.test_v4_trip -v
BASE_URL=http://127.0.0.1:8789 node --test --test-concurrency=1 \
  poc/map/server/avalon/test_v4_trip_browser.mjs \
  poc/map/server/avalon/test_trip_view_browser.mjs \
  poc/map/server/avalon/test_recheck_view_browser.mjs \
  poc/map/server/avalon/test_reachability_browser.mjs
git diff --check
```

The location and retained navigation suites also audit the v4 settings request. With the repository's existing Playwright Test dependencies available locally, run them serially.

```sh
AVALON_REPLAY_URL=http://127.0.0.1:8789 \
  node poc/map/web/node_modules/@playwright/test/cli.js test \
  --config poc/map/e2e/point-selection/playwright.config.ts --workers 1 \
  poc/map/e2e/overlay/device-location.spec.ts \
  poc/map/e2e/point-selection/retained.replay.ts
```
