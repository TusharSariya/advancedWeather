# Joint policy outcomes with shared unknowns (#744)

This offline experiment implements the fixed-weight world join from the [v4
proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269).
It replays the [shared-quality counterexample](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646097)
with synthetic inputs.

## Interface

Construct the table with [`join_worlds`](../../../../../poc/map/server/avalon/v4_worlds.py).
Call it once per frozen snapshot and physical hypothesis with the following inputs.

- `snapshot` and `policies` identify the frozen run and the comparison policies.
- Each `World` has a fixed weight and a `WorldKey(snapshot, site, member,
  latent_draw, signal)`. Use the same key for all policies replayed in that
  world. The site is the joint input row's site identifier. A policy's
  actual visit or action belongs to upstream replay. Use explicit signal IDs
  for branches such as stale or absent updates.
- Supply one `PolicyOutcome` per policy and key, even on zero-weight rows.
  Use a fixed quality in [0, 1] or `Unknown(name)`. Reuse the name everywhere
  the same unknown value applies, including across distinct world rows.
- `member_weights` independently declares every member's total weight. The
  declaration must sum to one and the world rows must reproduce each member's
  mass exactly. All completions retain every world's supplied weight.
- `domains` maps each referenced unknown name to a nonempty sequence of
  admissible finite qualities. The default is the Cartesian product of these
  domains. For coupled unknowns, pass the permitted complete assignments as
  `compatible`. Each case assigns every unknown and uses only domain values.

Weights and qualities accept integers, fractions, finite decimals and finite
floats. Floats use their shortest decimal representation. Use `Fraction` or
`Decimal` for exact values upstream. A duplicate or unmatched key, missing
policy row, mismatched snapshot, inconsistent mass, or invalid assignment
raises `ValueError`.

`JointWorlds.worlds` retains named unknowns and weights in the supplied world
order. The quality tuple follows the supplied policy order. Use
`unknown_weight("home", "drive")` to get the weight of rows with an unknown
for either selected policy, counting each affected row once. A call without
policy IDs covers all policies. `JointWorlds.completions()` yields the joint
assignments and complete world tables with exact fractions. Each table keeps
the same world and policy order.

## Offline verification

Run the [synthetic tests](../../../../../poc/map/server/avalon/test_v4_worlds.py)
from the repository root.

```sh
python3 -B -m unittest poc.map.server.avalon.test_v4_worlds -v
git diff --check
```

The test gives the four worlds masses 0.4, 0.3, 0.2 and 0.1. Home has
unknown outcomes on 0.1 of the mass and drive on 0.3. The paired union
of unknown weights is 0.3, including the shared row at mass 0.1.
There are six completions for `x ∈ {0, 0.70, 1}` and `u ∈ {0, 1}`.
With drive cost 0.08 and regret price 0.5, the drive-minus-home margin at
the three values of `x` is −0.20, zero and +0.06. Each result holds for
both values of `u`, whose home and drive qualities are identical.
Additional cases cover shared IDs across rows, explicitly coupled domains,
and malformed, mismatched or incomplete inputs.

## Trip replay handoff

Supply frozen keys, complete policy rows, and admissible assignments from
upstream replay. Evaluate both policies in each yielded table before
comparing across tables. The number of completions gives no probability
for an assignment. Use only justified weights and preserve the raw
unknown mass in evidence. Evaluate structural alternatives in separate
tables and carry their individual results forward.

The finite library depends on caller-supplied coverage and compatibility.
Enumeration can grow as the product of domain sizes. Continuous uncertainty,
variable weights and policy selection require further work. This experiment
used synthetic fixtures, a local copy of the worked example, and zero
provider requests or downloads. Provider coverage and field skill remain
unmeasured.
