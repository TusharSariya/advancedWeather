# Exact three-layer cloud overlap (#740)

This offline experiment implements the common-support case from the [v4
proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269).
Use it when the three cloud fractions refer to the same area and the reported
total is their union.

## Interface

The [solver](../../../../../poc/map/server/avalon/v4_overlap.py) exposes
`overlap_candidates(layer_fractions, union_fraction)` and
`column_score_bounds(layer_fractions, union_fraction, scores)`. Pass fractions
in [0, 1], with layers ordered low, middle, high. Each law contains eight
fractions indexed by mask bits low = 1, middle = 2 and high = 4. A score vector
uses the same order.

| Index | Covered layers |
| --- | --- |
| 0 | Clear |
| 1 | Low |
| 2 | Middle |
| 3 | Low and middle |
| 4 | High |
| 5 | Low and high |
| 6 | Middle and high |
| 7 | Low, middle and high |

Use integers, `Fraction` values, finite `Decimal` values or finite floats.
The solver treats the shortest decimal representation of each float as exact.
Use `Fraction` or `Decimal` when upstream precision must be preserved. Malformed
inputs, out-of-range fractions and incompatible unions raise `ValueError`.
The two extrema each contain an exact `value` and its witnessing `masses`.
Tied extrema use the first witness in ascending triple mass and pair order,
where each pair is ordered by its missing layer.

```python
from poc.map.server.avalon.v4_overlap import column_score_bounds

bounds = column_score_bounds(
    (0.4, 0.5, 0.5), 0.8, (1, 1, 0, 0, 0, 0, 0, 0)
)
# bounds.minimum.value == Fraction(1, 5)
# bounds.maximum.value == Fraction(1, 2)
# bounds.maximum.masses[7] == Fraction(1, 10)
```

For layer fractions `c_i`, union `C` and overlap excess `d = sum(c_i) - C`,
the triple mass `t` runs from `max(0, d - C)` to `min(min(c_i), d / 2)`.
At each `t`, a pair that omits layer `i` has minimum mass
`max(0, d - t - c_i)`. The sum of the pair masses is `d - 2t`. Assigning all
residual mass after the minima to each pair gives the corners at fixed `t`.
Between changes in the active minima, each corner is affine in `t`, so any
linear score reaches global bounds at an endpoint or a breakpoint `d - c_i`.
The solver deduplicates the resulting laws, which can include feasible points
along edges as well as vertices.

## Offline verification

From the repository root, run the [synthetic tests](../../../../../poc/map/server/avalon/test_v4_overlap.py)
with Python's standard library.

```sh
python3 -B -m unittest poc.map.server.avalon.test_v4_overlap -v
git diff --check
```

The grid test checks 3,641 compatible inputs in tenths. It fixes clear mass
and independently solves the four marginal and union constraints on all 29
invertible mask bases. The solver covers all 11,801 distinct reference vertices
counted across those inputs. Its 12,761 unique candidates across the same
inputs each have nonnegative mass, sum to one and reconstruct the marginals
and union exactly. The clear-or-low-only score reaches 0.50 at `t = 0.10`,
above the comparison value of 0.47. Restricting `t` to the endpoints and
midpoint gives a best score of 0.45. The negative checks include impossible
unions, invalid shapes, booleans and nonfinite inputs.

## Trip replay handoff

These fixtures provide synthetic, single-column bounds for fixed scores.
Trip replay must supply the support and union interpretation for each
eligible input and keep the original provider values alongside the derived
laws. When the interpretation is unsupported or the fractions are
incompatible, record the joint derivation as unavailable. An uncertainty
interval for rounded fractions needs its own model. Spatial dependence,
motion, time continuity, optical scoring and field validation require
additional evidence. This run used no provider samples, downloads or
billable requests.
