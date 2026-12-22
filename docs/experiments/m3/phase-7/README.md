# M3.7 combined replay proof (#361)

Evidence date: 2026-12-22. Base: `65e50cda8af683b282c2b96595cd3fb9dbecf9e8`.
This combines [#389 cutoff](../cutoff/README.md), [#390 station evidence](../stations/README.md),
[#391 bundle](../bundle/README.md) and [#392 audit](../audit/README.md).
The [machine-readable trace](trace.json) records the successful [proof](proof.py).

The proof copies the permitted real #370 capture from the private external store
before opening SQLite. It freezes at complete receipt, appends a synthetic
correction received exactly ten minutes later, and uses the actual #390
normalization and partition functions for a synthetic observation one minute
after departure (received two minutes after) and an explicit missing report.
The original frozen decision and a fresh earlier-cutoff selection are unchanged.
The late correction has the explicit exclusion reason `received after cutoff`.
A decision fifteen minutes later selects the correction. Its payload deliberately
matches the original: this tests version eligibility, not changed forecast skill.

Two independent clean stores restore the selected original bundle. Full receipts,
all six object bytes (854,659 bytes), selected record references and the #392
semantic snapshots match exactly, including all eight town/time inputs for
St. John's and Whitbourne. These are the retained illustrative town indices;
independent spatial recomputation is not tested. Removing a forecast object from
the bundle makes a third restore raise `PackageError`, without refetch. No
alternative site is assumed observed. The two station rows remain exclusively
later/unknown proxy evidence; the absent report retains `no_report`, not failure.
The station partition is checked separately and never inserted as a forecast.

## Baseline comparison and limitations

The corresponding [M2 walkthrough](../../m2-walkthrough/README.md) reports
synthetic site comparisons (80%/20% at frame 6) and M1 home/leave-now/leave-later
outcomes of 20/20/5 minutes. Those are simulation baselines, not measurements.
This proof strengthens their replay provenance with retained provider derivatives
and real object integrity checks; it does not rerun or replace that trip scoring,
compare accuracy across different dates, or infer observing minutes from cloud.
No observer-facing recommendation or settled design decision changes. The only
changed decision here is the deliberately later selection of a synthetic revision.

Retained provider evidence consists of the original decoded HRDPS derivative and
its terms/provenance; the correction, station observation and report gap are local
simulations. Native issue/release remain unknown separately from run and receipt.
Real station receipt history, observer outcomes, alternative-site observations,
independent spatial alignment and calibrated probabilities remain unresolved.
No M4 skill claim follows. The original input and all temporary derivatives stay
outside Git. Retention permission has no scheduled expiry in the retained record;
all temporary stores are deleted on exit. There is no recurring refresh.

## Reproduce

From the repository root, using Python 3 and the permitted private #370 capture:

```sh
python3 -B docs/experiments/m3/phase-7/proof.py
python3 -B -m unittest poc.map.server.m3.cutoff.test_cutoff poc.map.server.m3.stations.test_stations poc.map.server.m3.bundle.test_bundle poc.map.server.m3.audit.test_audit -q
git diff --check
```

Actual: integrated assertions pass and 12 focused tests pass. A checkout alone
cannot supply the private capture; missing or ambiguous real input stops the run.
The trace contains only aggregate checks and timestamps, never raw cell values.
The Python network guard blocks/counts socket creation, connections and DNS;
this runner uses no subprocess or native network client. It is not an OS network
sandbox. Observed requests/attempts: 0; external bytes: 0; cost: $0. No download,
deployment, GitHub write or epic closure is performed by this proof.
