# Local eclipse geometry

[#709](https://github.com/TusharSariya/advancedWeather/issues/709), part of #692.
Checked December 23, 2026 UTC. [Trace](trace.json) contains synthetic eclipse records
and the eligible retained Moon positions from the two public town anchors.

## Adapter and handoff

`eclipse_sky` accepts the existing [EventSpec and provenance contract](../planets/README.md).
Solar inputs bind the event to latitude, longitude, height and height datum. A
topocentric separation track supplies independently timed UTC knots and an
explicit piecewise-linear support model. The adapter solves crossings of the
sum and absolute difference of the fixed apparent radii for external and
central contacts. It reports maximum obscuration as the overlapping fraction
of the apparent solar disc over the supplied track. The result keeps the C1–C4
interval, partial-phase intervals and the C2–C3 interval with their contact
uncertainty. `full_c2_c3` requires the entire central interval, including the
declared timing margin, to fit after setup and within the request. Partial-only
records carry C1 and C4. Unsupported or ambiguous geometry returns a reason.

The grazing check requires evidence of lunar latitude coverage and verified
limb geometry. SLDEM2015 is limited to ±60° lunar latitude even if an input
claims a wider envelope. The adapter uses round discs, so even in-coverage
grazes need a future limb-adjusted timing model for precise contacts.

Lunar records preserve the supplied penumbral, partial and total intervals,
which may nest. A site-matched airless Moon centre-altitude track and its
declared uncertainty determine each phase's mathematical horizon status.
Full phase coverage includes the timing margin. Above-horizon intervals
intersect the usable request window and exclude both the altitude and contact
uncertainty bands. A track with explicit interpolation support is required.
Missing phase contacts or unsupported altitude leave the state unresolved.
The top-level horizon status describes the outermost phase intersecting the
usable window. All reported time intervals use UTC.

M5.5 can take the mathematical phase windows and qualify them against a terrain
mask. M5.7 can use the original phase windows, contact uncertainty and usable
intersections in replay. Terrain, lunar limb visibility across the local
horizon, refraction, instrument detection and weather judgement remain open.

## Synthetic acceptance

| Expected | Observed |
| --- | --- |
| Simulated C2 at 18:01:00 UTC and C3 at 18:03:00 UTC retain all 120 seconds | St. John's is total with 120 seconds of full C2–C3 support. Setup at C2 with a 1-second timing margin makes full support false and preserves both contact times. |
| Partial-only event has no central contacts | Whitbourne has C1 at 17:59:00 and C4 at 18:05:00 UTC, with no C2 or C3. Maximum obscuration fraction is 0.893573438, consistent with independent vertical-strip integration of the fixture discs. |
| SLDEM2015 alone at 65° cannot resolve a precise graze | Positive and negative 65° withhold contacts, even when the fixture asserts ±90° coverage. A mismatched observer height also withholds contacts. |
| Flag a lunar phase wholly below the horizon | At St. John's all three simulated phases are below the mathematical horizon. Whitbourne's simulated total phase has a 23-second guaranteed above-horizon intersection after timing and altitude uncertainty. |
| Reject an incomplete track or input received too late | Both leave the relevant result unresolved. Exact-only altitude samples cannot supply continuous phase coverage. |
| Keyboard replay with external requests blocked | Chrome passed both 1280×900 and 320×812 proof views. The keyboard switched towns and events, preserved the central duration and reported below-horizon and missing phase states. Zero external attempts. |

## Retained evidence and open checks

[#515](../../../m4/ui/source-18/README.md) and
[#516](../../../m4/ui/source-19/README.md) provide local-contact absence and
path-edge, elevation and limb guidance. The approved local cache held no
eclipse, lunar limb or SLDEM2015 source objects. The retained NASA/JPL Horizons
campaign supplied exact airless Moon positions at 01:00 UTC. The cache read
used immutable, read-only SQLite with the existing rights, receipt, checksum
and expiry checks. St. John's showed 63.5° altitude and Whitbourne 63.2°.
The production Avalon sky inspector replayed the Moon at both browser widths
with external requests blocked. The initial production run timed out while
waiting for the forecast control. The unchanged rerun passed.

The cache-to-view trace preserves those selected UTC positions and shows that
the adapter returns `lunar-phase-times-unavailable` for both. The focused proof
view consumes the snapshot without a server. The production sky inspector
still shows positions, with eclipse integration left for the parent replay.
Real solar contacts, observer height verification at the event, real lunar
phase/track overlap, local lunar limb coverage and grazing accuracy remain
open. The fixed-radius, linear fixtures exercise supported arithmetic and
eligibility. They supply no field observations or validation of eclipse
prediction accuracy. Additional provider requests, bytes downloaded and spend
were zero.

## Offline rerun

From repository root, using cached Python packages and locally installed
Chrome and Playwright Core:

```sh
export PYTHONPATH=poc/map/server
uv run --offline --with fastapi==0.115.12 --with httpx python -B -m unittest \
  poc.map.server.avalon.test_eclipse_geometry poc.map.server.avalon.test_event_geometry \
  m4.sky.test_sky m4.sky.test_capture -q
uv run --offline --with fastapi==0.115.12 python -B \
  -m poc.map.server.avalon.test_eclipse_geometry --trace
node poc/map/server/avalon/test_eclipse_geometry.mjs
python3 -B -m unittest discover -s tests -q
git diff --check
```

Set `PLAYWRIGHT_MODULE` to the path to the existing Playwright Core
`index.mjs` if it is installed outside this checkout. To reproduce the exact
checked-in JSON, use `--trace-retained` while the original December campaign
is eligible. After expiry, `--trace` reruns the synthetic inputs and the
browser uses the preserved redacted snapshot. Twenty-two focused and upstream
unit tests and eight repository tests passed. The upstream capture tests
emitted SQLite connection ResourceWarnings.
