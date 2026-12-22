# Newfoundland map combined verification - #256

2026-12-21. Application under test: `66484eac7b098533dcca04fad7a8d372fc7a70b3`.
This commit adds packaging and verification only; no upstream behavior changed.
[Rerun commands](../../../poc/map/README.md) are from the repository root.
All weather values are synthetic, not observations or calibrated probabilities.

| Child | Evidence rechecked |
| --- | --- |
| #250 [PR #304](https://github.com/TusharSariya/advancedWeather/pull/304) | Deterministic scene, references and invalid data |
| #251 [PR #306](https://github.com/TusharSariya/advancedWeather/pull/306) | Shell lifecycle, responsive bounds, separate live geography below |
| #252 [PR #305](https://github.com/TusharSariya/advancedWeather/pull/305) | Canonical API bytes/digests and error responses |
| #253 [PR #307](https://github.com/TusharSariya/advancedWeather/pull/307) | Reordering, corruption, deadlines, stale results, playback |
| #254 [PR #308](https://github.com/TusharSariya/advancedWeather/pull/308) | Independent geographic lookup, unknown/zero/outside, pixel registration, stale renderer |
| #255 [PR #309](https://github.com/TusharSariya/advancedWeather/pull/309) | Controls, keyboard, time, failed map/readouts and recovery |

Production integration checks compare the served manifest to generated data and
all 19 canonical responses to their hashes. Widths 320/375/1280 show both towns,
frame 6, keyboard End and return, and layer toggles. Permanent startup style
failure leaves both readings available; seeking to 7 and retrying restores the
map with the current time. Failed/corrupt responses are rejected and retried.
Reverse response completion preserves the last selection; autoplay 17 to 18
stops; backward stepping crosses midnight before restoring 6.

The renderer harness separately checks projected samples at both towns, ±0.01
cell edges, unknown channels, zero versus missing, outside boundaries, actual
pixel values at zoom 6/10/16 and labels above weather. Its controller integration
checks delayed rendering, basemap replacement, hidden stale work and recovery.
The controller suite tests stalled data and rendering past separate deadlines,
pause/retry and rejection of expired results with a deterministic clock.
These harness checks supplement, rather than imply pixel instrumentation of,
the production browser tests. Accessible names, range values, formatted time,
focus return and status text are automated; speech output is not tested.
Offline browser destinations are loopback only; external requests are blocked.
No geolocation prompt, private position persistence, paid service or weather
provider is part of these tests.

## Separate supervised real-basemap evidence

Root orchestrator supplied this evidence; the worker did not repeat the session.
Terms and provider quick start were rechecked 2026-12-21 before the session.
Fresh dependency install/build, real local API, original scene, Chrome
159.0.8154.113, 1280×800. One 30.663-second session: island fit and Avalon zoom.
Only remote destination: `tiles.openfreemap.org`. 28 requests; 26 completed,
619,210 completed response-body bytes; two ERR_ABORTED during zoom. These bytes
exclude protocol overhead and incomplete responses. Initial readiness 1.114 s.
No denial or throttling. Coast/water/roads/labels and linked attribution visible.
Cloud only, both, fog only, neither, then both were inspected. St. John's 80%
with fog and Whitbourne 20% without fog remained unchanged through zoom.
Keyboard frame 14 displayed midnight, 0%/70%, no fog; frame 6 restored values.
No imagery or traces are redistributed. Public town points and synthetic values only.
Exact zoom numbers were not recorded; island-fit and Avalon extents are the
available evidence. No screen-reader, hardware performance or field validation.
Zoomed marker partly behind timeline until pan, and southern edge under desktop
timeline: layout polish remains with #267. Epic closure is not implied.

Launcher negatives: occupied 48321, empty existing scene directory and missing
npm each exited 1 with a clear error. Validation intentionally preserves bad
files. Shell tests pass with no API at port 8000 and log expected proxy failures;
they are shell checks, not API evidence. Served integration uses the real API.
Initial integration fault injection raced initial map readiness: weather failure
briefly appeared then the retry control disappeared. The deterministic fault test
now waits for map readiness before injection. The startup race remains a defect
candidate for #255; no upstream fix was made to hide this observation.

Final expected/actual results: build passed (existing bundle-size advisory);
8 served browser tests, 7 controller groups, 4 API tests, 4 scene groups,
2 renderer browser groups, 6 controls cases and 7 shell cases passed.
Relative links and `git diff --check` passed; no CSV changes. Python dependency
emits an existing asyncio deprecation warning. Exact packaging revision is the
commit containing this report; the tested application revision is pinned above.
