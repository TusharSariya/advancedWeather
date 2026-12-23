# V4 integration error

Verified offline on 2026-12-23 for [#746](https://github.com/TusharSariya/advancedWeather/issues/746). The calculations use synthetic examples from the [final v4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269) and its [#750 fixtures](../benchmarks/README.md). Requests, bytes transferred and spend were zero.

## Interface for Trip replay

- For an explicit finite library, call `evaluate_exact(cases, home=..., prices=..., numerical_error=..., switch_hurdle=..., unresolved=...)` in [v4_error.py](../../../../../poc/map/server/avalon/v4_error.py). It reuses the [#745 replay](../margins/README.md), including weight and completion witnesses, abstention and the separate switch hurdle. The exact fractions have zero simulation allowance. Use zero numerical allowance for fully exact inputs or pass a justified nonnegative downward bound in paired utility units for upstream numerical error.
- For stochastic integration, create a `SamplingPlan` before sampling with a fixed number of replications, an alpha strictly between zero and one, and one `PayoffRange` per prespecified directed contrast. Keys are `(case, vertex, candidate, rival)`. Use a single named vertex when the model has fixed constraints and no optimization vertices. Give known lower and upper payoff bounds for each contrast under the full model support.
- Call `evaluate_sample(plan, replicates, numerical_error=...)`. An input row contains a paired payoff for every declared key. Compute each row by independently replaying the entire coupled suite with the same evening for both policies, including all model members at their fixed masses. Share paths within a row as dictated by the model. Across rows the design requires independent, identically distributed whole-suite replications. Declare that design with `FIXED_SUITE`.
- Each output provides the observed mean, the simulation allowance, the numerical allowance and the adjusted lower margin. For contrast width R, J declared directed comparisons and n whole-suite replications, subtract R × sqrt(ln(J/alpha)/(2n)). The implementation computes an upward allowance and uses exact fractions for subsequent arithmetic. Deduct numerical error separately. Minimize the adjusted lower margins over all declared cases, vertices and feasible rivals for each candidate. Require a strict positive minimum and apply the separate home switch hurdle. Keep uncovered or unresolved alternatives visible and withhold an overall recommendation when they can affect it.

Every replicate must have exactly the declared comparisons, and the input must supply exactly the fixed count. Invalid probabilities, bounds, nonfinite payoffs, malformed comparison keys and out-of-range values raise `ValueError`. The design declaration rejects explicitly adaptive, dependent or unsupported designs. The caller must establish independence, complete model support and prespecification. A complete payoff table alone cannot establish those properties. Multiple policies, scenarios, members or time steps within a single replication do not increase n. A seed and a completed run alone do not establish valid sampling.

## Offline evidence

Run from the repository root.

```sh
python3 -B -m unittest poc.map.server.avalon.test_v4_error poc.map.server.avalon.test_v4_margins poc.map.server.avalon.test_v4_benchmarks -v
python3 -B -m unittest discover -s tests -v
git diff --check
```

- Exact replay of the two opening paths with late mass in [0.60, 0.80] gives a drive-minus-home interval of **[0.12, 0.52]** and a conditional drive winner. A separate numerical allowance of 0.12 makes the lower margin zero and withholds a winner.
- A constructed batch of 500 complete four-contrast rows checks the simultaneous deduction at J = 4, R = 2 and alpha = 0.05. The allowance is **0.1324** to four places. The 0.12 lead becomes about **−0.0124**, so the positive margin requirement fails. The deterministic batch exercises arithmetic and coverage validation.
- In the rare-fog fixture, an observed batch without fog gives a raw lead of 0.0005, while the exact model margin is −0.0005. The bound withholds that lead. A zero-width contrast in the same batch has zero simulation allowance and still receives the supplied numerical deduction.
- Failure tests cover changed sample counts, partial suites, duplicate comparisons, unsupported sampling declarations and malformed numeric data.

The result bounds integration error for the given model and fixed comparison family. Finite exact replay only covers its supplied library. Continuous, unbounded, adaptive or learned alternatives need their own justified method before use in a recommendation. No provider validation, field calibration, trip-success probability or forecast-skill estimate was established.
