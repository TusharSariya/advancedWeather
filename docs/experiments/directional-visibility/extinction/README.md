# M5.5.3 · Direct cloud extinction along resolved paths

2026-12-22 · Offline synthetic experiment for [#720](https://github.com/TusharSariya/advancedWeather/issues/720). The [fixture](synthetic-paths.json) and results below are simulated. They contain no retained provider or field observations.

The [integrator](../../../../poc/map/server/avalon/path_extinction.py) consumes the ordered [M5.5.2 geometry intervals](../rays/README.md), including clear intervals and explicitly unresolved portions. For each occupied cloud component, multiply its extinction coefficient in km⁻¹ by the interval's slant length in km, sum the unitless terms, and evaluate $T=\exp(-\tau)$ once. Use distinct components when several resolved layers contribute extinction over the same interval. The geometry intersection flag describes support for cloud occupancy. The transmission formula uses only segment optical depth. Provider fractional cover is passed through as descriptive metadata. Satellite inputs are absent from this replay. Any later use of satellite context depends on its own masks and valid times.

Each trace carries the site, UTC valid time, and shared scenario ID, plus the original segment, known optical-depth contribution, and missing coefficient names. Explicit grid gaps and unknown layers stay in the trace. With unresolved support, transmission is unknown and its conservative bounds are zero and the transmission computed from the known depth. A known intersection can coexist with unresolved attenuation. A path with only a possible intersection has unknown intersection status. These are bounds from nonnegative extinction with no finite upper bound for missing depth.

## Uniform slab and zenith

| Check | Expected | Actual |
| --- | --- | --- |
| 2 km occupied at 0.5 km⁻¹ | Depth 1, transmission $e^{-1}$ | 1, 0.3678794412 |
| Same path split at 0.25 and 1 km | Unchanged depth and transmission | 1, 0.3678794412 |
| 90% overhead and aligned at both heights | 9 of 10 equal-area zenith columns intersect cloud | 9 of 10 at each UTC time, provider cover remains 0.90 |
| Partial support with known depth 0.5, one missing coefficient and a grid gap | Unknown transmission bounded above by $e^{-0.5}$ | Unknown, bounds [0, 0.6065306597] |

The occupied zenith columns cross two consecutive 1 km slabs at 0.5 km⁻¹. Each gives transmission 0.3678794412, while the clear column gives 1. The traced fraction counts occupied zenith columns. Individual transmission remains a separate quantity.

## Shared midpoint and strips

The local flat-slab fixture takes one alignment from the [strip counterexample](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20645470). Two 30° rays span one 2 km strip width horizontally over the same slab thickness of $2/\sqrt{3}$ km. The clear strip runs along the y axis and covers $-1.5 < x < 0.5$ km. The northward ray stays in the gap. The eastward ray leaves the gap with 25% of its slant length remaining. Both have midpoint $(0,0)$ horizontally at mid-height. The separate centroid comparison samples the midpoint's clear state for both rays and predicts zero intersections.

| Path | Expected cloud support | Actual occupied slant length (km) | Actual intersection | Actual transmission |
| --- | --- | ---: | --- | --- |
| Parallel | Entire path clear | 0 | No | 1 |
| Crossing | Last quarter occupied | 0.5773502692 | Yes | 0.7492555731 |
| Crossing, only occupied interval masked | Last quarter unresolved | Unknown | Unknown | Unknown, bounds [0, 1] |

The baseline uses one fixed spatial cloud field across both rays. The comparison uses a single strip orientation and offset, so it demonstrates a disagreement case without estimating how frequently it occurs.

## Stacked cloud alternatives

The [three-layer examples](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646024) hold each layer at one-half areal cover and the union at three-quarters. Each occupied layer contributes depth 0.5. A column passes when direct transmission remains at least 0.5 over the fixed ten-minute window. The fixture holds occupancy fixed over that window. The replay checks both endpoints using the same column scenario across times and the paired site control. Clear and singly occupied columns pass with transmission 1 and 0.6065306597. Double and triple occupancy give 0.3678794412 and 0.2231301601.

| Synthetic field | Clear | Each singleton | Each pair | Triple | Expected pass fraction | Actual pass fraction |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Whitbourne A | 1/4 | 0 | 1/4 | 0 | 1/4 | 2/8 |
| Whitbourne B | 1/4 | 1/8 | 0 | 3/8 | 5/8 | 5/8 |
| St. John's control | 1/2 | 0 | 1/2 for low and middle only | 0 | 1/2 | 4/8 in either comparison |

The same Whitbourne layer marginals and union admit rankings on either side of the synthetic control. Both overlap fields remain available in the fixture. The pass fractions describe equal-area columns in a frozen simulation.

## Offline rerun and handoff

Run from the repository root with Python 3.10 or newer.

```sh
python3 -B -m unittest poc.map.server.avalon.test_path_extinction poc.map.server.avalon.test_ray_geometry -v
```

All six extinction checks and seven ray geometry checks passed. M5.5.4 and M5.5.5 can use the returned direct transmission, uncertainty bounds, segment support, and site/time/scenario identity. The fixtures assign extinction rather than deriving it from water content, particle size, or retrievals. Real cloud fields, layer overlap and persistence, instrument thresholds, satellite masks and valid times, and observational validation of extinction and sightline alignment remain open.
