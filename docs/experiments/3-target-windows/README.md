# Jupiter geometry and duration integration

This bounded integration for [#3](https://github.com/TusharSariya/advancedWeather/issues/3) joins the retained [#18 tracks](../18-jupiter-track/README.md) with [#19 rules](../19-event-windows/README.md). Checked offline on 2026-12-21. [example.json](example.json) gives public illustrative coordinates, assumed observer height, UTC trajectory samples, angular convention, method, duration goal and results for both sites.

Run from the repository root with Python 3 and IANA timezone data.

```sh
python3 -B docs/experiments/3-target-windows/proof.py
```

The command independently reruns both upstream proofs and compares this integration with the retained example. It uses standard-library imports and performs no network reads or file writes.

The common session is 2027-01-10 01:30–02:00 UTC, Jan 9 22:00–22:30 in America/St_Johns. Synthetic accepted visual-detection intervals are [01:30, 01:36) and [01:39, 01:45). The supplied quality applies to these intervals at both sites. Changing only the rule keeps the provider geometry unchanged.

| Case at each site | Expected | Observed |
|---|---|---|
| Ten continuous minutes | Fail, longest run 360 seconds | Fail, 360 seconds |
| Ten accumulated minutes | Pass, sum 720 seconds | Pass, 720 seconds |
| Duplicate six-minute interval | Fail, union 360 seconds | Fail |
| Adjacent six-minute intervals | Pass continuous | Pass |
| Missing ephemeris or session boundary sample | Unknown | Unknown |
| Missing quality evidence | Unknown | Unknown |
| Null, malformed, nonfinite or out-of-range trajectory angles | Unknown | Unknown |
| Known empty accepted intervals | Fail | Fail |

The final output is `PASS: two sites, unchanged UTC geometry, 720 accumulated / 360 continuous seconds, missing evidence unknown`. Trajectory validation requires UTC timestamp keys and finite numeric azimuth/elevation pairs within [0, 360) and [-90, 90] degrees. Invalid geometry returns `unknown` with `invalid_ephemeris` before duration evaluation. Null boundary values, malformed pairs, strings, booleans, nonfinite values and out-of-range angles are tested under both rules. The proof checks equal UTC sampling at both sites and verifies that rule evaluation never mutates their trajectories. Upstream proofs retain the reversed-longitude, absent ephemeris, local-midnight, overlap, contact and instrument-quality cases.

The consumer reads `trajectory` for geometry and selects `continuous` or `accumulated` for the goal. #4 can apply a horizon to the true-north-clockwise, topocentric AIRLESS angles. #10 and #11 must intersect their accessible session and quality intervals before applying the rule. Missing input produces an explicit unknown result. The example is restricted to Jupiter 599 and the retained illustrative sites with assumed 50 m ellipsoid height. Other targets, heights and sessions require their own validated input. Contacts are explicitly inapplicable for this duration goal. #19 supplies contact semantics for event-specific consumers.

The trajectory contains the retained 30-minute provider samples. No geometry is interpolated at synthetic interval endpoints. This proves the integration of immutable sampled geometry and supplied accepted intervals. Minute-level clearance, weather, access, telescope detail, actual observing conditions and interpolation error remain unverified. The synthetic interval totals cannot establish forecast accuracy or real trip benefit.

The #18 report contains the retained provider reference comparison and its evidence limitations. #19's [merged event rules in PR #206](https://github.com/TusharSariya/advancedWeather/pull/206) and [instantaneous shadow follow-up in PR #209](https://github.com/TusharSariya/advancedWeather/pull/209) supply its separate historical validation. The shadow follow-up was awaiting independent review when this integration was prepared. #3 closure requires the orchestrator to verify both child handoffs and attach their final PR evidence. This experiment changes no shared proposal or settled decision.
