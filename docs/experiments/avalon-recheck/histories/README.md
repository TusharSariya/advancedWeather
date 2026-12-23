# Avalon recheck decision histories

[#734](https://github.com/TusharSariya/advancedWeather/issues/734) supports
[#697](https://github.com/TusharSariya/advancedWeather/issues/697).
Verified December 23, 2026 with the [simulation fixture](simulated.json).
The fixture uses abstract feeds, synthetic snapshots and no private locations.
Its arrival is 21:50, setup ends at 22:05, and the requested interval is
[22:05, 22:20) in `America/St_Johns` on January 10, 2027.

## Simulated checks

| Case | Expected | Observed |
| --- | --- | --- |
| Decision at 20:30 NST (00:00 UTC next day) | Initial revision supports arrival and setup, with a gap after 22:10. | Initial revision selected with `interval_unsupported`. Removing or changing the later revision left the entire frozen history equal. |
| Recheck at 21:05 NST (00:35 UTC) | Last required parent at 21:04 completes the revised snapshot. | Revision selected with arrival, setup and continuous support. Issue was 20:40, release 20:45, source receipt 20:55 and complete receipt 21:04. |
| Move last required parent receipt to 21:06 | Recheck falls back to the initial revision. | Both decisions selected the initial revision. The retrospective audit marked the later revision `late` at both cutoffs. |
| Aurora target at 22:00 only | The instant has no support at 22:05 or throughout the requested interval. | Arrival, setup and continuous coverage all false. An extra test at exactly 22:00 supported the instant with continuous coverage still false. |
| Expired snapshot and absent feed | Keep retention expiry distinct from missing data. | The expired feed has `missing_snapshot` and `expired`. The absent feed has `missing_snapshot` alone. |

The aurora instant adapts the
[#28 timing fixture](../../28-aurora-lead/README.md) to the local trip clock.
That original example is expressed in UTC. An explicit cached interval
can contribute continuous coverage up to its exclusive end. Adjacent
intervals can join. The test that introduces a one-minute gap removes
continuous support. Deadline and route feasibility remain separate inputs
from #733.

## Retained evidence

The only retained input used here is the committed
[#710 public-town trace](../../avalon/event-geometry/aurora/retained.json)
of [#468 OVATION evidence](../../m4/aurora/README.md). It records an
observation at 15:03 UTC on December 22, 2026, source receipt at
15:09:42.979643 UTC, complete indexed receipt at 15:09:51.530908 UTC,
and one target at 16:25 UTC. There is no evidenced issue time, predictive
driver or quality in that trace. Its original 15:10 UTC cutoff and 16:25 UTC
exact setup both preserve `unverified` for St. John's and Whitbourne, even
at exact target. This check replays derived metadata from the extant trace
and does not reopen the underlying cache or put the old sample into the
January simulation. No provider operations or new costs were incurred.

## Handoff to #735

Call `replay_decision` for each cutoff with the fixture's same feeds, arrival,
setup and end. Consume `Replay.history` in the policy. The immutable history
contains UTC times, the selected snapshot reference per feed, the three
coverage checks and fallback reasons. Use `display_times()` for local labels.
The audit in `Replay.exclusions` can see later arrivals and is solely for
retrospective debugging. The original history can be retained without
keeping or exposing that audit.

A feed identifies one site and product. The adapter must supply a complete
parent receipt list with explicit unknowns, a qualified forecast flag and
the effective retention expiry across required inputs. Each feed pins one
revision by initialization and complete receipt and leaves gaps visible in
that revision. The experiment has no ensemble path input. Feed coverage
alone does not establish trip success, travel feasibility or optical
visibility.

Historical revisions from a real pair of trip decisions, a common real
weather and aurora interval, verified issue and driver evidence, and local
optical observations remain open. The committed trace confirms its
original exact-target exclusion, while the simulated late-revision cases
verify the decision logic.

## Offline rerun

From the repository root:

```sh
python3 -B -m unittest poc.map.server.avalon.test_recheck_history poc.map.server.avalon.test_timeline_index -v
python3 -B docs/experiments/28-aurora-lead/proof.py
python3 -B -m unittest discover -s tests -v
git diff --check
```

Expected and observed results are 12 focused and timeline tests passing,
the #28 proof reporting `all assertions passed`, and all eight repository
preflight tests and the whitespace check passing. The focused suite requires only the Python
standard library and installed IANA timezone data.
