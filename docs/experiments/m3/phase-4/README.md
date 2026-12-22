# M3.4 combined evidence (#358)

Evidence date: 2026-12-22. Local synthetic proof only; no forecast skill or
calibrated probability claims. Child reports: [#378 summary normalization](../statistics/README.md),
[#379 member continuity](../members/README.md), and [#380 fallback and cost decision](../ensemble/README.md).
The [combined proof](proof.py) and [actual trace](results.json) integrate these
adapters and the temporary #365 package store without changing shared code.

## Observed acceptance evidence

The summary retains eight descriptive records with no member identity and
`fullMemberCapability=false`. Member a retains St. John's scores 9,8,7 and
Whitbourne 1,2,3; b reverses these rankings. Reordering Whitbourne alone leaves
all keyed normalized member rows and completeness identical. Package content
identities can change with serialized order; they are not compared as forecasts.
Removing one whole member leaves expected/present/complete counts 2/1/1 and one
explicit absent identity. It is not filled with summary values or another member.

The reused #380 checks pass all 16 combinations of summary-only, complete,
partial and unavailable data with unknown-price, Requester Pays, permission and
path holds. Respectively they retain 0,12,11,0 member rows and 0,2,1,0 complete
paths out of two expected. Missing-cell counts are 12,0,1,12. Unknown-price reads
remain held; counting transport and socket interception observe zero attempts.
This is an offline refusal to initiate access, not a tested production billing
gate. All distributions remain null, including the complete synthetic case.

The corresponding retained summary baseline is [#197](../../wn3-summary-comparison/README.md):
three simulated routes agree on six keys per statistic and preserve zero/null,
while eight negative cases fail. M3 adds standard-deviation normalization and
separate coherent member paths; it does not improve measured forecast skill.
The baseline mean/median fields differ from M3 mean/standard deviation. Summary
valid times are 2027-01-10 00:00–01:00 UTC (local 2027-01-09); member times are
2030-01-01 01:00–03:00 UTC (local 2029-12-31). These original fixtures are not
joined into a same-window scientific comparison. Within each member, both towns
share the same three-hour window. Release, issue, complete receipt and validity
remain separate; child tests reject late receipt. Display uses America/St_Johns.

## Reproduce and limits

From repository root, Python 3 with system IANA timezone data, standard library:

```sh
python3 -B docs/experiments/m3/phase-4/proof.py
python3 -B docs/experiments/m3/ensemble/proof.py
python3 -B -m unittest poc.map.server.m3.statistics.test_statistics -v
PYTHONPATH=poc/map/server python3 -B -m unittest m3.members.test_members -v
python3 -B docs/experiments/wn3-summary-comparison/proof.py
git diff --check
```

Observed: combined assertions pass; eight adapter tests pass; baseline proof
passes. Child negative tests include absent cells, duplicated paths, corrupted
local package bytes and late receipt. No CSV changed. Relative links resolve.

Retained provider documentation is historical evidence in #197 and the
[#198 disposition](../../wn3-transfer-pilot/README.md), not newly verified source
coverage. Actual provider grid cells, member continuity, original receipt,
compressed size, access, latency, prices and calibration remain unresolved.
Illustrative town anchors are public, not verified grid centers. Arbitrary member
scores and cloud statistics are not comparable observer outcomes.

No design decision changed: default transport remains disabled. Live member
transport requires its own owner decision, verified rights and permissions,
known prices including Requester Pays, bounded requests/bytes/retries, cadence,
retention and stop conditions as detailed in #380. This run makes zero external
requests, transfers zero external bytes, spends $0 and schedules no refresh.
Temporary packages are deleted; synthetic proof and trace remain in Git.
