# Frozen local cutoff decisions (#389)

Evidence date: 2026-12-22. Synthetic fixtures only; no measured forecast skill or
provider coverage is established. Uses the existing [package store](../packages/README.md)
and the [availability rule](../../../decisions/0001-forecast-availability.md).

Run from a clean checkout with Python 3 (standard library only):

```sh
python3 -B -m unittest poc.map.server.m3.cutoff.test_cutoff -v
```

Five tests passed on Python 3.15.2. Fixtures are the named IDENTITY and MANIFEST
constants in the focused test module; all payloads are synthetic empty arrays.
No files need downloading. Tests create and remove temporary stores.

## Procedure and interface

Construct `CutoffStore(PackageStore(root))`, with root outside Git, preferably the
same externally configured M3_STORE used by the importer. Call
`freeze(decision_utc, revision, selector)` with an explicit UTC Z timestamp,
nonempty decision revision string, and the package identity without its revision.
The selector includes one source, run, complete lead window, field, level, member
and grid. It never combines packages or substitutes a different run.
`reopen(decision_utc, revision)` returns the original persisted choice and verifies
its objects again. An empty selection is frozen too. Use a new decision revision
to reconsider imported evidence; the old revision cannot change its selector.

The SQLite ledger stores package IDs, package revision, frame validity, original
source hashes and stored object hashes, plus explicit exclusion reasons. It does
not copy payloads. SHA-256 checks detect accidental ledger corruption; they are
not authentication against an actor who can rewrite both data and hashes.
PackageStore enforces current retention and object integrity on every reopen;
deleted, expired or corrupt evidence fails closed without reacquisition.

Eligibility requires explicit complete receipt at or before departure, coherent
run/issue/release/receipt ordering, and one frame for every requested lead.
Explicit null issue and release are allowed once receipt is known; run must
precede receipt. Null publication fields remain unchanged in the package. Optional per-frame source,
run and revision declarations must agree with the package. Completeness is checked
against the identity's lead list, not a provider schedule. Payload cell validation
belongs to intake: this selector verifies immutable object bytes and frame metadata.
Candidates rank by run, issue (or run when unknown) and complete receipt timestamps. Equal top ranks are
excluded as unresolvable ties, regardless of revision label or catalogue order.

## Expected and actual evidence

- The synthetic 23:00 issue received at 23:55 is selected at 00:00.
  Its correction received at 00:10 is selected at 00:15. Both passed.
- Restarting the ledger and importing the correction preserve the old decision ID
  and hash. A newly frozen 00:00 revision excludes the correction as late. Passed.
- Unknown receipt, missing lead frames, mixed frame revisions and equal timing
  ties produce explicit reasons and no unsafe selection. Passed.
- Corrupt/deleted objects, denied retention, modified ledger bytes and reuse of a
  decision revision with a different selector fail closed. Passed.
- Socket creation is denied during the late-correction/restart test; two packages
  sharing the same object leave one blob. Passed.

## Cost, retention and limitations

External requests: 0. Network bytes: 0. Cost: $0. Refresh: manual calls only.
Runtime SQLite metadata and packages remain outside Git. Ledger metadata persists
until its external store is removed; it contains no payload copy. Package retention
continues to follow PackageStore policy and explicit purge/delete operations.

This does not prove actual complete receipt at a provider or independently verify
source GRIB hashes. Importers must supply trustworthy receipt evidence and complete
lead identities. The check cannot detect an importer falsely declaring a shortened
lead list as the whole requested window. No production data, spatial coverage or
forecast accuracy was validated. No API, network fallback or acquisition is added.
Downstream disconnected replay and comparison consumers can reference this ledger,
but integration is separate work.
