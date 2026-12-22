# Local package API fixture evidence

On 2026-12-22 the synthetic endpoint test passed using Python 3.14 and the existing map server virtual environment. These fixtures demonstrate transport and identity checks, not measured forecast skill or verified native provider indices.

Run from the repository root after installing the map server requirements:

```sh
python3 -B -m unittest poc.map.server.extensions.m3_packages.test_api -v
```

`build_fixture(root, revision='1')` in the test module builds an explicitly synthetic two-time package in a temporary store outside Git and returns its ID. Revision 2 creates the second manifest. Set `M3_STORE` to the store directory before starting the existing loopback server. Discovery includes `m3_packages`; M2 routes are unchanged. The server opens SQLite read-only and never creates a missing store or acquires provider data.

All paths below start with `/api/extensions/v1/m3_packages`:

- `GET /catalogue`: verified supported packages with provenance and native UTC times.
- `GET /<packageId>/times`: provenance and native UTC times.
- `GET /<packageId>/point?run=2030-01-01T00:00:00Z&validUtc=2030-01-01T01:00:00Z&cutoffUtc=2030-01-01T00:00:00Z&generation=1&lat=47.56&lon=-52.71`
- `GET /<packageId>/area` with the same identity/time parameters and `west=-53&south=47&east=-52&north=48` instead of point coordinates.

Point and area return identical cell index 1, value 25 and units `%` in the fixture. Results include `provenance`, `generation`, `sites`, `cells`, and `coverage`. Provenance retains package/run/member/grid/revision, issue, release, complete receipt, validity, cutoff and original frame digest separately. Unknown issue/release time remains null. Arbitrary metadata, local files, raw payloads, attribution and URLs are excluded from the public projection. Coverage reports returned count, missing-value count and available/outside status. Area selection uses cell centres; point selection uses convex native quadrilateral containment with the lowest index resolving shared edges. Outside points never select a nearest cell.

The test seeks generation 1 then 2 and simulates completion in reverse order: only generation 2 commits. Consumers must implement this generation check themselves. Invalid versions are excluded from discovery. Cross-run, missing-time and before-receipt reads return a fixed `PACKAGE_UNAVAILABLE` error without private paths. Path-like IDs fail; remote addresses receive `LOOPBACK_ONLY`. No stale fallback is available. Invalid or missing query parameters use FastAPI validation responses, which may echo the submitted query but never store metadata.

There were zero provider requests, zero provider bytes, $0 spend and no deployment. Fixture bytes live only in automatically deleted temporary directories. Real projection geometry, dateline handling, field observations, browser race integration, actual provider licensing text and large-package performance remain unverified. Source timestamps and native indices must be validated during intake. The test uses in-process HTTP through the real `create_app` extension registry and checks the existing M2 missing-scene response.

Review verification also binds frame validity exactly to the unique identity lead list (sparse leads are supported), rejects file aliases/missing objects, and checks optional manifest/frame run and revision claims. Chronology requires run, any known issue/release, then receipt in nondecreasing order. Point/area optionally accept `revision` and reject a mismatch. A correctly hashed package containing a cross-run frame fails the real endpoint check; nine malformed variants fail and sparse-lead/later-issue/null-issue cases pass. Both test methods passed after these checks were added.

Cell projection preserves a safe `missingReason` in both point and area reads. Known values always have a null reason. Null values retain only `masked_cell`, `missing_value`, or `outside_coverage`; absent, unrecognized, or non-string reasons become `masked_cell`. This prevents arbitrary package strings or private paths from leaking through reasons. Endpoint regression fixtures cover all three allowed codes, an omitted reason, a private-path string, a non-string reason, and a known value with an unsafe reason; coverage missing counts remain consistent.
