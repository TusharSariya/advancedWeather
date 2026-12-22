# Replay drift audit (#392)

Evidence date: 2026-12-22. Python 3.15.2, standard library only. The
[retained #391 bundle input](../bundle/README.md) was copied outside Git before
opening any store. Two fresh stores restored the same receipt and six objects
(854,659 bytes). Their canonical IDs, full receipt, native run/issue/release and
valid times, units, ordered cell indices, null masks, all cell values and eight
town values agreed. No fields are excluded as volatile. Receipt hashing also
compares provenance and all manifest fields. Differences print category names,
never payloads or coordinates.

Run from the repository root:

```sh
python3 -B -m unittest poc.map.server.m3.audit.test_audit -v
python3 -B -m poc.map.server.m3.audit
```

The second command requires the permitted private capture in
`~/.advancedWeather/m3`; it cannot be reproduced from the checkout alone.
The original is only copied, never opened with a writing SQLite connection.
All stores, bundles and mutations are temporary and removed on exit.

Expected and actual results:

| Check | Actual |
| --- | --- |
| Two fresh imports and selections | zero differences; eight town values |
| Append synthetic late observation and correction candidates | both excluded: `received after cutoff`; fresh earlier selection unchanged |
| Independently change units | `units integrity failure` |
| Independently remove non-town cell | `indices integrity failure` (also masks/values) |
| Independently advance complete receipt beyond cutoff | no selection; `received after cutoff` |
| Network guard | zero attempts, zero transferred bytes, $0 |

Unit/cell mutations are republished with valid package hashes, so the audit tests
semantic drift rather than only corrupted bytes. Changed package/receipt IDs
are also reported. All mutations are synthetic. The observation-labelled
candidate uses the forecast package contract to exercise candidate exclusion;
it is not a real observation ingestion integration. Native issue and release
remain unknown, separately from run and complete receipt. The cutoff displayed
in `America/St_Johns` is `2026-12-22T06:44:37.210127-03:30`.

The guard counts and blocks Python socket creation, connection and DNS calls;
it is not an OS network sandbox and does not monitor subprocess/native traffic.
The runner invokes neither. No provider request or raw download occurs. Existing
retention permission has no expiry; temporary audit copies are deleted. Real
payloads and mutated derivatives are never committed. Tests use synthetic
snapshots and verify guard restoration and each comparison category.

This verifies reproducibility of the retained decoded derivative, not a new
GRIB decode, field observations, forecast accuracy or calibration. Spatial
checks reuse the stored St. John's and Whitbourne town indices from #391;
independent geographic recomputation remains outside this audit. M3.8.5 can
consume the redacted output and these limitations without the private payload.
