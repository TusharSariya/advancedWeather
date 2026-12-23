# V4 paired utility margins

Verified offline on 2026-12-23 for [#745](https://github.com/TusharSariya/advancedWeather/issues/745). The computations use synthetic worlds from the v4 proposal and local test fixtures. Provider acquisition, live policy replay and field validation remain open. Requests, bytes and spend were zero.

## Interface for Trip replay

Call `compare_margins(cases, home=..., prices=..., switch_hurdle=..., error_allowance=..., unresolved=...)` in [v4_margins.py](../../../../../poc/map/server/avalon/v4_margins.py). Each named structural case supplies a [#744 joined world table](../worlds/README.md) and one `Burden` per `(WorldKey, policy)` pair. Use total round-trip driving hours and deliberate wait hours. Route feasibility, evidence availability and the distinction between wait and other delays belong to the caller. List uncovered or unresolved alternatives in `unresolved` to block an overall recommendation while retaining supported comparisons.

A case with `mass_ranges=None` uses the joined weights exactly. A tuple enables redistribution within each member at its original total. Give overlapping subsets of world keys as `MassRange` constraints with lower and upper mass in [0, 1]. Use equal bounds to fix a draw or subgroup mass. The same completion and weight vector apply to both policies in each subtraction. Shared unknown assignments come from the joined world's domains or explicit compatibility table and apply across all rows. Structural hypotheses with different allowed weight constraints belong in separately named cases. Every case must cover the same snapshot and policy set.

`Prices(preferred_drive, drive, excess, wait, regret)` expresses nonnegative costs in quality units. Each world charges total driving, excess above the preferred duration, deliberate wait, and positive quality regret relative to home. Without `prices`, the result gives component bounds and a frontier. Supply `preferred_drive` in that mode to evaluate excess hours. The frontier removes a policy when a rival is always at least as good in each expected component and has a uniform strict edge in at least one. Every policy stays in the priced comparison.

Each bound includes the named case, complete shared assignment and world weights at an endpoint. Pairwise reports show quality gains and losses before cancellation as well as net component differences. Policy reports include expected bounds and the maximum supported round-trip drive. A conditional winner needs a strictly positive lower utility advantage over every rival after subtracting the caller's error allowance. The result identifies the limiting rival. The separate switch check compares the adjusted drive-away-versus-home margin to the user's minimum improvement, allowing equality at that minimum. A zero unadjusted utility found at an evaluated vertex retains an exact tie witness. A named winning policy still represents only the supplied finite cases.

## Offline results

Run from repository root.

```sh
python3 -B -m unittest poc.map.server.avalon.test_v4_margins poc.map.server.avalon.test_v4_worlds poc.map.server.avalon.test_v4_benchmarks
python3 -B -m unittest discover -s tests -v
git diff --check
```

- The fixed-mass [published regret example](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646097), also reproduced by [#750](../benchmarks/README.md), gives drive minus home in **[−0.20,+0.06]**. The away quality **0.70** ties at either tested value of shared quality. The joined table retains **0.30** total unknown weight.
- In a separate three-world fixture, the cross-member frequency constraint gives the late opening weight **[0.50,0.65]** with fixed member masses **0.80** and **0.20**. Margin endpoints are **+0.12** and **+0.42**. Each witness reproduces its constraint and endpoint.
- Without prices, the quality gain and additional burden keep drive and home on the frontier while home dominates the wait fixture. The priced test charges all four components. The separate home hurdle can fail even when drive wins the comparison, and an error allowance equal to the lowest raw margin blocks a winner.
- Contradictory valid mass limits produce abstention, including when another case has a strong positive margin. Malformed limits, incomplete burdens and nonfinite or Boolean numbers raise `ValueError`. The #744 join rejects illegal worlds and incompatible assignments.

## Limits

Fixed weights use direct evaluation. Variable weights define a bounded linear program over complete worlds. The reference eliminates one coordinate per positive-mass member and enumerates intersections of independent active inequalities, checking every candidate against every constraint. A bounded nonempty polytope has vertices, and a linear objective attains both endpoints at vertices. Computations use exact fractions. A case above 50,000 candidate active systems abstains. This is a small finite reference, with combinatorial cost in the weight dimension and completion library. Larger variable-weight libraries will need a scalable solver and independently checked guarantees.

Caller-supplied structural cases, constraints, qualified policies and error allowances determine the scope of the result. The reference does not estimate a simulation allowance, enclose a continuous model, validate provider evidence, or calibrate any observing outcome.
