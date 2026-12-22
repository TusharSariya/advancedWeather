# Ensemble fallback and cost decision (#380)

Evidence date: 2026-12-22. This local synthetic demonstration uses the actual
[#378 summary adapter](../statistics/README.md) and [#379 member reader](../members/README.md),
including the #365 package store. No forecast skill, provider coverage or calibrated
probability is measured. Transport remains disabled in every case.

Run from a clean checkout with Python 3 and system IANA timezone data:

```sh
python3 -B docs/experiments/m3/ensemble/proof.py
python3 -B -m unittest poc.map.server.m3.statistics.test_statistics -v
PYTHONPATH=poc/map/server python3 -B -m unittest m3.members.test_members -v
```

Observed environment: Python 3.15.2, standard library only, no installation.
[results.json](results.json) records the actual output of [proof.py](proof.py).
The procedure normalizes the existing summary fixture, writes the existing
paired member fixture into temporary packages, reopens it through `read_paths`,
and asserts the counts below. Partial removes member a's St. John's lead 3 cell.
Each case is repeated under four holds: unknown price, Requester Pays, missing
permissions and incomplete paths (16 scenarios). A counting transport raises on
any attempt; socket construction and connection are also intercepted. Expected
and actual attempts: **0 in every scenario and 0 total**. The eight upstream
adapter tests also pass. This harness tests offline fallback, not a production
permission gate or SDK interception guarantee.

| Case | Summary records | Member rows | Complete paths | Missing member cells |
|---|---:|---:|---:|---:|
| Summary-only | 8 | 0 | 0/2 | 12 |
| Complete | 8 | 12 | 2/2 | 0 |
| Partial | 8 | 11 | 1/2 | 1 |
| Unavailable | 0 | 0 | 0/2 | 12 |

Expected and actual counts agree. No summary is expanded into members; no
missing cell is imputed; `distribution` stays null even for complete examples.
The partial case's incomplete path remains identifiable and cannot support a
complete comparison. Unavailable has neither summary nor paths. Cost hold stays
visible even when local paths are complete.

Summary fields are total cloud mean (%) and standard deviation (percentage
points), two towns at 2027-01-10 00:00 and 01:00 UTC (local date 2027-01-09).
St. John's means are 40,40 and Whitbourne 60,60, with spread 10,20 at each town.
Members are raw illustrative scores, not cloud fractions: a has St. John's
9,8,7 versus Whitbourne 1,2,3; b reverses those patterns. Their valid times are
2030-01-01 01:00 through 03:00 UTC, local 2029-12-31 21:30 through 23:30.
The two fixtures deliberately retain their original distinct runs and fields;
there is no same-window scientific comparison or join between them. Each
member comparison uses the same window at both sites. Issue and complete
receipt remain distinct from valid time; the readers enforce their own cutoffs.
Both fixtures use illustrative town anchors (47.56,-52.71), (47.42,-53.55), not
verified grid centers. Summaries cover no member cells and neither fixture
supports actual observer outcomes.

## Cost decision and limits

The retained [#198 disposition](../../wn3-transfer-pilot/README.md) establishes
an offline simulation with live pilot pending, not measured access or billing.
The [#14 budget](../../14-weather-read-budget/README.md) gives a synthetic cold
canonical reserve of 34 calls and 32,360,000 response bytes for eight fields,
64 members and three aligned hours. Its selected numeric output is 12,288 bytes;
these are assumed caps, not measured compressed sizes or an access grant.
Our JSON fixture bytes reported in results are serialized member rows only,
excluding package metadata and interpreter memory. They cannot estimate remote
transfer. Remote byte estimate and price remain unknown, not zero-price claims.

This run uses 0 external bytes, 0 requests, $0 external spend and no refresh.
Temporary packages are deleted after each scenario. Synthetic fixtures, code
and results remain in Git indefinitely; no provider data is retained. Future
reads require a separate owner decision specifying verified object paths and
generations, complete member/field/time coverage, rights and permissions,
Requester Pays billing project and applicable rates, request/byte/retry caps,
range enforcement, region and retrieval charges, retention, cadence and stop
conditions. Metadata and discovery must be included in that budget. Unknown
price, rights or paths cannot be resolved by initiating access here.

Handoff to M3.4: use these counts and the partial missing-cell failure trace;
real source availability, compressed size, latency, cost, historical receipt,
full-window joint outcomes and calibration remain unverified. No shared
contract or live transport was changed.
