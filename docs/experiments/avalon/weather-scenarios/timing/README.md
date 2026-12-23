# Timing sensitivity of short clear intervals

December 23, 2026 UTC · [Issue #727](https://github.com/TusharSariya/advancedWeather/issues/727) · [M5.6 parent](https://github.com/TusharSariya/advancedWeather/issues/695)

The seeded fixture misses a two-second obstruction at both 60- and 10-second sampling. In draw 0, St. John's passes at both cadences, then fails at one second. This verdict is **unresolved under cadence sensitivity**. The hourly snapshots alone leave continuous clearance unknown at both towns.

## Fixture and scoring

[The simulation](simulate.py) borrows one 0.25 member-parent weight from the [#724 synthetic paths example](../mixture/README.md). The synthetic parent ID records provider, model, initialization, revision and track. Four child realizations reuse this identity with distinct replicate IDs. Each carries exactly 0.0625, with only the tested parent's 0.25 subtotal represented. Seed 727 generates one shared low- and high-cloud strip field per replicate. Each layer is an opaque strip with half-open spatial bounds. Either strip blocks the sightline. The strips advect at a constant 10 m/s, with fixed synthetic projections 400 m apart along the flow. This shifts the crossings 40 seconds between the two public town labels. The offsets and strips are invented and represent no actual site geometry or cloud values.

The event is 2030-01-01 01:00:00–01:02:00 UTC (December 31, 2029, 21:30–21:32 Newfoundland standard time, `America/St_Johns`). Both sites use the same 120-second usable window with zero setup and pack-up in this fixture. The goal is a **precommitted 60-second exposure starting at second 0** with clear contact at second 24. The longest uninterrupted opening is a separate diagnostic and need not cover that contact.

The native sampling interval is 3,600 seconds, with snapshots at seconds 0 and 3,600. The second snapshot is outside the event, and native support establishes no positive-duration opening. Native persistence extends the first snapshot. The 60-, 10- and 1-second modes sample that same realization and hold each result up to the next sample or event end. For the exact synthetic comparison, the layer position varies linearly with time and cloud state is piecewise constant at strip crossings. [#741](../../../m5/v4/paths/README.md) also shares advected draws across sites and evaluates tile crossings. This fixture uses directly specified strip bounds and assumes no linear interpolation of hourly cloud fractions.

The longest-run, fixed-exposure and contact results use the [#742 scorer](../../../m5/v4/exposures/README.md). The fixture supplies synthetic margin bounds for each span. In sampled modes those bounds express the hold rule. A held sample can determine the simulated contact verdict even when no sample lands at contact.

## Cadence comparison

Lengths are seconds in draw order 0–3. Joint outcomes pair St. John's with Whitbourne on each draw, and report their **unnormalized parent mass**.

| Mode | Longest opening, St. John's | Longest opening, Whitbourne | Joint 60 s exposure | Joint contact |
| --- | --- | --- | --- | --- |
| Native snapshots only | Unresolved, 0–120 each | Unresolved, 0–120 each | Unknown/unknown 0.25 | Unknown/unknown 0.25 |
| Native persistence | 120, 120, 120, 120 | 120, 120, 120, 120 | Pass/pass 0.25 | Pass/pass 0.25 |
| 60 s sample and hold | 120, 120, 120, 60 | 120, 120, 120, 120 | Pass/pass 0.25 | Pass/pass 0.25 |
| 10 s sample and hold | 100, 90, 90, 60 | 120, 120, 120, 100 | Pass/pass 0.25 | Pass/pass 0.25 |
| 1 s sample and hold | 75, 63, 55, 57 | 63, 62, 95, 85 | Fail/pass 0.25 | Fail/pass 0.0625, pass/pass 0.1875 |
| Exact crossings in the fixture | 75, 63, 55, 57 | 63, 62, 95, 85 | Fail/pass 0.25 | Fail/pass 0.0625, pass/pass 0.1875 |

In draw 0 the forced low-cloud strip blocks St. John's over **[23, 25)**. The one-second trace sees blocked samples at 23 and 24, then exits the strip at 25. The 10-second samples at 20 and 30 both see clear. At Whitbourne the same strip blocks **[63, 65)**, after the exposure. St. John's still has a 75-second opening later in the event, which cannot recover the precommitted exposure or the missed contact.

Across the cadence and persistence assumptions, St. John's exposure is unresolved on all four draws (0.25) and contact is unresolved on draw 0 (0.0625). Whitbourne's simulated verdicts agree across those assumptions. The per-draw flags and opening bounds are in the [trace](trace.json). These changes come from re-sampling the same weather realization. The differences between realizations are synthetic scenario variation. Four equal-weight replicates of one parent supply no estimate of actual weather uncertainty, forecast skill or trip success.

## Conditional moving-tile result

The [moving-tile discussion](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646026) and [#750 motion benchmark](../../../m5/v4/benchmarks/README.md) use independent tiles of clear mass 0.8, uniform initial phase along one row and 10 m/s axial translation. In ten minutes the path travels 6 km. Over `k + r` tile widths with integer `k` and `0 ≤ r < 1`, it visits `k + 1` tiles with mass `1 − r` and `k + 2` with mass `r`. The conditional survival is `0.8^(k+1) × (1 − r + r × 0.8)`.

| Tile width | Conditional continuous clearance over 600 s |
| --- | ---: |
| 1 km | 0.8⁷ = 0.2097152 |
| 12 km | (0.8 + 0.8²) / 2 = 0.72 |

Both conditional results match the analytic example in [#741](../../../m5/v4/paths/README.md). They straddle the example's stationary home mass of 0.60. The width changes the result through assumptions about spatial dependence and motion, a separate sensitivity from sampling cadence.

## Offline rerun

From the repository root, using Python 3.10 or later:

```sh
timing=docs/experiments/avalon/weather-scenarios/timing
PYTHONPATH=. python3 -B "$timing/simulate.py" | cmp - "$timing/trace.json"
python3 -B -m unittest poc.map.server.avalon.test_v4_paths poc.map.server.avalon.test_v4_exposures -v
git diff --check
```

Expected and observed results are a byte-identical trace, four weights of 0.0625, identical paired results on the repeated seed, detection of [23, 25) at one second, and both exact conditional tile values. The script also checks that the alternate seed changes the simulated draws and that the joint masses conserve the parent at every cadence. All 12 path and exposure tests passed.

## Retained evidence and handoff

The [#724 retained audit](../mixture/README.md#retained-coverage-audit) establishes matched hourly point coverage in two comparison windows. This run used fixtures only and spent $0. Hourly inputs alone cannot establish continuous clearance. One-second hold matches the exact result here because the simulated crossings sit on whole seconds. The [#742 subsecond fixture](../../../m5/v4/exposures/README.md#fixture-results) shows how one-second samples can miss shorter interruptions even when cadence comparisons agree.

[M5.5](https://github.com/TusharSariya/advancedWeather/issues/694) can use this temporal limit when interpreting the visibility trace. [M5.7](https://github.com/TusharSariya/advancedWeather/issues/696) can carry unresolved continuity and contact through the observing goal while proceeding with its single-model comparisons. High-cadence observations at both sites, real contact and uninterrupted-opening validation, fitted distributions and humidity tie breaking remain open. Provider cadence and production defaults lie outside the experiment.
