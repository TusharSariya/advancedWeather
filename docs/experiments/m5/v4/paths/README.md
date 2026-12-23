# Regional weather paths (#741)

This experiment builds synthetic regional cloud-mask fields from pinned member
inputs following the [v4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269).
One draw is shared across all sites and rays queried for a member.

## Trip replay interface

Pass already eligible records to [the sampler](../../../../../poc/map/server/avalon/v4_paths.py).
The upstream caller owns cutoff, receipt, expiry, rights and field alignment.
Keep the source provenance alongside the inputs and tie each run and revision
to the original pin.

| Input | Contract |
| --- | --- |
| `PinnedMember` | Source ID, offset-aware run initialization, revision, member or deterministic ID, parent mass and a tuple of footprints. |
| `Footprint` | Name, west/south/east/north bounds in a shared local projection in km, and a tuple of time-ordered frames. Rectangles are disjoint, with west and south included. |
| `CloudFrame` | Offset-aware validity, a tuple of low/middle/high/total fractions or `None` per missing field, and a common-support union flag. Set the flag only when using that documented interpretation or explicitly testing it. |
| `PathModel` | Stationary or advected square tiles, or parallel strips. Set width in km, east/north velocity in km/s and an optional exact unit normal for strips. |

The [pinned path baseline](../../../avalon/weather-scenarios/mixture/README.md)
supplies member identities and weights. A replay adapter must supply all
four cloud fields together at the same member, footprint, validity and
revision. Preserve masks as missing inputs and keep original values in
`draw.parent`. Use `Fraction` for exact masses when members share a weight
such as 1/3 or when other arithmetic precedes construction.

Call `build_paths(members, model, seed=741, replicates=n)` separately for
each pinned source and structural alternative. The subtotal may be below
one when a source contributes part of a mixture. Each draw has mass
`parent.mass / n`. Keep missing draws in that mixture. To compare models,
replay every policy on each model's draw set and retain the model identity.

`draw.mask_at(footprint, valid, (x, y))` returns the
[overlap solver's](../overlap/README.md) mask index or `None`.
For each eligible frame, the law uses midpoint triple mass and equal
residual pair allocation. Interpolation is linear in the eight mask
masses between supported hourly neighbors. An unsupported union,
incompatible fractions, a missing field or a missing hourly bracket
leaves the derived law unavailable. Out-of-range or nonfinite fractions,
duplicate members, and malformed geometry raise `ValueError`.

`draw.clear_window(footprint, start, end, first_xy, last_xy)` returns
`pass`, `fail` or `unknown` for mask zero on a straight, time-linear
projected segment inside one footprint over the closed window. It checks
the tile crossings and frame knots, including the conditions between them
and at the endpoints. Missing support cannot give a pass. A known cloudy
instant is enough to give a fail. Windows extending beyond the footprint,
including cross-footprint queries, return unknown. The reference
implementation also returns unknown when a grid axis would require more
than 10,000 intervals.

Tile ranks and offsets come from a stable seed, pinned identity and
replicate index, with each rank further keyed by tile. Site, ray, query
order and time do not enter that key. Motion changes which tile is sampled.
The same regional seed drives a given model comparison. Strip ranks vary
across the strip normal and stay constant along the strip.

## Offline verification

From the repository root, run the [path tests](../../../../../poc/map/server/avalon/test_v4_paths.py)
and the overlap tests using the Python standard library.

```sh
python3 -B -m unittest poc.map.server.avalon.test_v4_paths poc.map.server.avalon.test_v4_overlap -v
git diff --check
```

For the synthetic zenith example, a 10 m/s deck moves 6 km in ten minutes.
With 1 km tiles an axial ray visits seven tiles almost surely. At
instantaneous clear fraction 0.8, continuous survival is exactly
`0.8**7 = 0.2097152`. For 12 km tiles the path visits one or two tiles
with equal probability under uniform offset. Survival is
`(0.8 + 0.8**2) / 2 = 0.72`. In general, after travelling
`k + r` tile widths the idealized chance is
`clear**(k+1) * (1-r + r*clear)`, where `k` is an integer and `0 <= r < 1`.

| Synthetic case | Exact example | Clear draws with seed 741 |
| --- | ---: | ---: |
| Stationary home at clear fraction 0.60 | 0.60 | 609 / 1,000 |
| Inland, 1 km advected tiles | 0.2097152 | 200 / 1,000 |
| Inland, 12 km advected tiles | 0.72 | 724 / 1,000 |
| Inland, 1 km strips moving along their length | 0.80 | 805 / 1,000 |

Tests also check overlap marginals, obstruction between clear endpoints,
shared advection across distinct footprints,
hourly interpolation, missing support, reproducibility after member
reordering, and exact mass conservation with partial source weights.
The seeded counts check the implementation under the fixture models.
They establish no provider performance, gap frequency, or trip success.
This run used synthetic fixtures only and cost $0. Layer-dependent motion,
optical effects, jointly resolved cross-footprint windows, and calibration
against observed intervals remain outside this experiment.
