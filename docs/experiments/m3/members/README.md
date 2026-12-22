# Paired member continuity (#379)

Evidence date: 2026-12-22. Synthetic experiment only; no measured forecast skill.

The [fixture](fixture.json) contains two stable member IDs, two illustrative town
anchors and three hourly UTC leads. Member a has raw scores 9,8,7 in St. John's
and 1,2,3 in Whitbourne; member b reverses that ranking. Rows have shuffled lead
order. The test reverses package order on reopening. Scores are arbitrary fixture
values, never calibrated odds. Coordinates are illustrative public town anchors.

The reader keys paths by provider, run and member, checks row identity and
coordinates, validates UTC validity against run plus lead, and sorts each site's
leads. Every path is opened using `PackageStore.get`, including its retention,
manifest and object integrity checks. Issue time, complete receipt and valid time
remain separate; late receipts cannot enter the decision. Local display uses
`America/St_Johns`. Duplicate cells or repeated member paths fail closed, including
repeated packages or competing revisions. Missing cells stay missing.

From the repository root, with Python 3.9+ and timezone data available:

```sh
PYTHONPATH=poc/map/server python3 -B -m unittest m3.members.test_members -v
```

Actual result with Python 3.15.2: four tests passed. Expected and observed:

| Case | Expected / present / complete paths | Result |
| --- | --- | --- |
| Shuffle and reopen | 2 / 2 / 2 | Original member rankings retained; leads ordered |
| Remove one site lead | 2 / 2 / 1 | One missing cell exposed, no substitution |
| Omit second member too | 2 / 1 / 0 | Absent member remains separate |
| Duplicate cell or path | Rejection | PackageError |
| Corrupt stored bytes | Rejection | PackageError |
| Decision before complete receipt | Rejection | PackageError |

The 5,377-byte source fixture is retained in Git. Test packages are written to an
external temporary directory and removed at test completion; no periodic refresh.
External requests: 0; transferred bytes: 0; spend: $0. Standard library only.
No credentials, private observations or restricted forecasts were used.

M3.4.3 can consume the returned expected/present/complete counts, explicit missing
cells, absent identities and verified package references. This demonstrates local
identity continuity, not real provider member stability, spatial interpolation,
forecast calibration, ensemble weights, or a fallback/cost policy. Real-world
provider identifiers and revisions still require permitted source evidence.
