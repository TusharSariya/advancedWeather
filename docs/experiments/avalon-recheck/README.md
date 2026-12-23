# Avalon pre-departure and recheck replay

[#736](https://github.com/TusharSariya/advancedWeather/issues/736) draws on the
[fixed comparison](../33-trip-options/README.md), [timed route alternatives](alternatives/README.md),
[frozen forecast histories](histories/README.md) and [paired switching policy](switching/README.md).
Open **Trip → One recheck before continuing**. All drives, access, updates and
observing outcomes in that comparison are synthetic. The retained December
forecast appears separately within the same replay. No provider requests were
made and the replay cost $0.

## Synthetic replay

The route fixture is shifted forward one day to match the January 10, 2027
decision histories. The original decision is at 20:30 NST. Every plan uses
the 22:00–22:20 event, a continuous ten-minute minimum and the next-day
01:00 return deadline. Direct and stop actions retain stable plan IDs. The
per-case net scores use a binary observing goal with stipulated clear
intervals, 0.12 units per round-trip driving hour and 0.12 per hour of deliberate
waiting. An abort has no observing session.

| Case | Expected | Observed |
| --- | --- | --- |
| Stay, leave now, fixed delay | Stay and either 20:30 departure have 20 usable minutes in the clear case. The fixed 20:45 departure retains five minutes, below the threshold. | Matched. The late fixed trips remain visible with the route exclusion and scheduled capacity. |
| Final parent arrives 21:06 | Original history stays frozen. At 21:05, depart the stop on the predeclared return leg. | Selected the initial cloud revision and returned home at 21:35 after 60 total driving minutes. The 21:06 receipt appears in the retrospective audit as late. The return's net score is −0.13 with a −1.13 pair difference against staying home under the clear-case assumption. |
| Final parent arrives 21:04 | The 21:05 parked recheck selects B. Both onward branches are feasible with 15 scheduled minutes. | Selected B on the eligible replacement and became ready at 22:05. Home at 00:00 the next day after 160 driving minutes. The earlier home recheck at 20:40 still stays because it has the initial revision. |
| Final parent arrives 20:39 | A home recheck at the last useful departure of 20:40 can choose B from the eligible replacement. | Selected B through the same #735 rule, with ten minutes from 22:10. Without this early update the 20:40 home policy stays. Waiting until 21:05 at home stays in every case because both direct trips then miss the observing minimum. The additional synthetic receipt is a conditional example. |
| Initial retention ends at 21:00 | The original history stays frozen. Recheck has no eligible cloud snapshot, visibility is unknown and the return fallback is selected. | The new history shows expiry and the late replacement. The home outcome remains unknown with a 0–20 minute bound. An aborted plan still has zero planned observing minutes. |
| Joint update and outcome weights absent | Keep per-case paired score differences and bounds. | No aggregate expected gain, best fixed continuation or trip-success percentage is shown. The paired difference between the abort selected by the parked policy and the fixed abort is exactly zero. |

The [redacted trace](trace.json) records the conditional choices and retained samples.
The unweighted cases share a fixture evening ID and retain case IDs, action
IDs, receipt eligibility and paired state. The synthetic early home case
changes the update clocks after original departure. The expired case models
a changed retention deadline introduced after departure. Histories exclude
post-cutoff packets before choosing any action. The audit follows separately.
The home-wait comparison shares the same uncertain home outcome as “Stay
home.” The #735 focused tests also exercise equal stipulated quality with 45
and 75 mean driving minutes under declared synthetic weights.

## Independent retained evidence

The [M3 walkthrough](../m3/walkthrough/README.md) pins the real 00Z HRDPS
deterministic run and revision 1 for December 22, 2026 at 21:30 NST
(December 23 at 01:00 UTC). Source attribution is Environment and Climate
Change Canada. The immutable catalogue and verified frame payload, fixed
Trip API and browser agreed as follows.

| Public anchor | Native index | Centre lat, lon | Total cloud | Mask |
| --- | --- | --- | --- | --- |
| St. John's | 2552475 | 47.558944, −52.704780 | 98.975% | Clear |
| Whitbourne | 2494042 | 47.408556, −53.552440 | 82.775% | Clear |

Complete receipt and frozen cutoff are both `2026-12-22T10:14:37.210127Z`.
Issue, release and expiry are unspecified in this capture. The browser
checks provenance against the immutable index and decoded crop, including
the frame hash and source position. The retained record is one instantaneous
native total-cloud forecast. Visibility stays unknown. These
cloud values are independent of active selection and layer settings, and
the original run is pinned independently of the newer Avalon HRDPS run.
[ADR 0002](../../decisions/0002-provider-fidelity.md) defines the fidelity
criteria.

## Offline rerun

Run from the repository root with existing local dependencies and the permitted
M3 catalogue. The optional retained WeatherNext path in the browser command also
verifies the unchanged #732 and reachability context. Use an available loopback
port and installed Chrome.

```sh
PYTHONPATH=poc/map/server:. uv run --offline \
  --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.app --port 49736
```

In another terminal:

```sh
BASE_URL=http://127.0.0.1:49736 \
  AVALON_M3_STORE="$HOME/.advancedWeather/m3" \
  AVALON_RETAINED_CACHE="$HOME/.local/state/advancedWeather/m4-cache.sqlite" \
  PLAYWRIGHT_MODULE=../advancedWeather-M4/poc/map/web/node_modules/playwright-core/index.mjs \
  CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' \
  node --test --test-concurrency=1 poc/map/server/avalon/test_recheck_view_browser.mjs \
  poc/map/server/avalon/test_trip_view_browser.mjs poc/map/server/avalon/test_reachability_browser.mjs

DIRECTION_REPLAY=1 node --test poc/map/server/avalon/test_recheck_{policy,routes}.mjs \
  poc/map/server/avalon/test_trip_{windows,options,limits,quality,ranking,view}.mjs
python3 -B -m unittest poc.map.server.avalon.test_recheck_history poc.map.server.avalon.test_timeline_index -v
python3 -B -m unittest discover -s tests -v
python3 -B docs/experiments/33-trip-options/proof.py
git diff --check
```

The replay, Trip preference and reachability browser checks passed 11 tests at
1366 and 320 pixels with external requests blocked. The focused child suites
passed 64 Node tests, 12 history and timeline tests, eight repository unit
tests and the #33 fixed-option proof. The Markdown links, trace JSON and
whitespace checks passed.

## Integration handoff and open evidence

[#749](https://github.com/TusharSariya/advancedWeather/issues/749) can reuse
the Trip mount, the frozen histories returned by `/avalon/recheck`, and
`buildRecheckComparison` as a regression fixture. Use qualified common
outcomes and v4 comparisons for decision claims. The prices and binary
outcomes in this replay are stipulated and independent of the Quick and Long
fixture's preferences. They are available only inside these simulated
cases. The recheck UI operates offline with one fixed GET, carries no
device location and leaves Trip origin, layer selection and the main
forecast clock in their existing controls.

Real timed night access, pull-off permission, abort and return routes,
paired forecast revisions from both destinations and matched optical
outcomes remain open. #474 and #475 still need their integrated captures
and release checks. Browser phone testing uses a narrow desktop Chrome
viewport. Physical phone and assistive technology checks remain open.
