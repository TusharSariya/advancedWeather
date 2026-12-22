# M3.6 combined astronomy evidence (#360)

Evidence date: 2026-12-22. Offline integration at base `2f9a8ca` using
[#385 optical qualification](../seeing/README.md),
[#386 setup-time aurora](../aurora/README.md),
[#387 dated target geometry](../trajectory/README.md) and
[#388 independent observing methods](../observing/README.md).
The [combined trace](trace.json) contains 12 rows: two towns, two setup instants
and three methods. All condition records are labelled local simulations;
Jupiter positions are approximate calculations. These are not field observations,
verified provider coverage or measured forecast skill. No success probabilities
are asserted.

## Integrated result

[proof.py](proof.py) reads the exact retained #388 same-date evidence, recomputes
every optical qualification (including unsupported-source cases), aurora result
and town/instant geometry, and checks equality. It does not rewrite child inputs.
UTC joins hold December 23 01:30/02:40 fixed across method changes, displayed as
December 22 22:00/23:10 in America/St_Johns. Both public illustrative town anchors
are checked; optical spatial eligibility is still unverified.

| Combined case | Expected and actual |
| --- | --- |
| Ready 22:00, aurora target 22:00 | Point support only, zero remaining lead; visibility unknown |
| Ready 23:10, same target | Expired before setup, remaining lead −70 minutes; no arrival support |
| Transparency at 22:00 / 23:10 | Independent raw synthetic 0.8 / expired |
| Seeing at either instant | Expired; visual and camera also explicitly incompatible with telescope-only record |
| Withhold seeing record | Missing/unknown, independent transparency retained; no failed-observation label |
| Remove exact target sample, leaving other sample | Absent sample or brackets; no interpolation or extrapolation; independent optics retained |
| Change method at fixed town and time | Visual detection, camera detail and telescope detail remain separate unknown outcomes |

Source issue, complete receipt and validity remain separate in the retained
[#388 evidence](../../../../poc/map/web/src/extensions/m3-observing/evidence.json).
The trace retains aurora times and both UTC/local setup labels; analytic geometry
has no provider release/receipt. The withheld seeing label is a combined-test
representation of absence, not a claim that the UI exposes a missing-seeing
control. Likewise the bracket test calls the target sampler directly; #388's UI
removes the whole track. The method helper is tested with unknown detection and
sharpness independently; geometry and transparency do not supply those labels.

## Baseline and decisions

The [M1 #28 baseline](../../28-aurora-lead/README.md) already distinguishes the
22:00 target from 23:10 readiness. M3 preserves that refusal on December dates,
adds explicit point-only support at 22:00, and combines it with optics and geometry.
The [#19 baseline](../../19-event-windows/README.md) separates visual detection
from resolved detail; M3 retains that distinction for all three methods.
The [#30 baseline](../../30-seeing-benchmark/README.md) has no verified current
numerical seeing benchmark: neither clear clouds nor synthetic transparency
repairs this gap. The [M2 walkthrough](../../m2-walkthrough/README.md) remains
fixture evidence, not measured observing success. No settled design decision or
trip recommendation changes in this integration.

Retained provider reference evidence is limited to the January Horizons samples
used by [#18](../../18-jupiter-track/README.md). The trajectory suite reruns that
16-angle reference proof (maximum residual 0.048284211 degrees); it does not
validate absolute precision of the December approximation. No January angles
are relabelled as December. Real optical cadence/coverage, aurora receipt history,
independent December geometry accuracy, routes/access, useful observing duration
and equipment-specific calibration remain unresolved. Setup-instant evidence
cannot establish a common full-session trip comparison.

## Reproduction and validation

From repository root, Python 3 with system IANA timezone data, no downloads:

```sh
python3 -B docs/experiments/m3/phase-6/proof.py > /tmp/m3-phase-6-trace.json
cmp /tmp/m3-phase-6-trace.json docs/experiments/m3/phase-6/trace.json
python3 -B -m unittest poc.map.server.m3.seeing.test_seeing poc.map.server.m3.aurora.test_aurora -q
PYTHONPATH=poc/map/server/m3 python3 -B -m unittest discover -s poc/map/server/m3/trajectory -q
git diff --check
```

Actual: combined 12-row proof passed, seven optical/aurora tests passed, four
trajectory tests passed, trace reproduced byte-for-byte. Missing and incompatible
cases are asserted within the combined proof. Relative Markdown links resolve;
no CSV files changed. The child report records its two responsive browser checks;
this combined report does not claim a fresh browser run.

Requests 0, external bytes 0, spend $0. No deployment, refresh schedule or private
locations. Small public synthetic/calculated trace retained in Git indefinitely.
This report supplies combined acceptance evidence; epic closure remains an owner
decision.
