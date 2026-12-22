# Optical indicator qualification (#385)

Evidence date: 2026-12-22. This is an offline synthetic policy experiment,
not verified source coverage, field observations or measured forecast skill.
Python 3.15.2, standard library and system IANA timezone database.

Run from a clean repository checkout:

```sh
python3 -B -m unittest poc.map.server.m3.seeing.test_seeing -v
git diff --check
```

## Inputs and procedure

[fixture.json](fixture.json) contains two explicitly synthetic records. Each
retains its quantity, vertical interpretation, source, units, methods, issuance,
complete receipt and half-open validity interval. The decision cutoff is
2027-01-10T01:00Z; the evaluation instant is 01:30Z (22:00 on January 9 in
America/St_Johns). UTC joins use the strict parser from the
[#363 contract](../schema/README.md); no shared contract changes are made.

`qualify(record, cutoff, valid_at, method)` in
[poc/map/server/m3/seeing](../../../../poc/map/server/m3/seeing/__init__.py)
returns the retained record, independent coverage flag, reasons, local display
time, and either its unchanged numerical indicator or null. Validity does not
imply availability: complete receipt must be at or before cutoff and at or after
issue. Missing metadata suppresses the indicator. These are field-level optical
records, not replacements for the complete source envelope or spatial selector.
No coordinates are used or spatial coverage claimed.

## Expected and actual results

All four focused tests pass. At 22:00 transparency is synthetic-valid with its
unchanged 0.8 index 0–1 value. Seeing expired at 21:45, retains arcsec in source
metadata and has a null indicator. Its telescope explanation separates
atmospheric blur from focus, tracking and optics. Expiry is exclusive; validity
start is inclusive. Camera use of the telescope-only seeing fixture is suppressed.

Wrong level, absent units, unverified cadence, unknown source, cloud quantity,
missing receipt, late receipt, receipt before issuance and nonfinite value all
suppress the affected indicator. Independent qualification leaves the other
field untouched. Output copies prevent consumers from modifying the input.
There is no cloud-to-seeing conversion and no conversion of indices to odds;
`successProbability` is always null.

## Eligibility and handoff

The [#30 report](../../30-seeing-benchmark/README.md), including its subsequent
bounded 404 probe, does not verify a current numerical seeing benchmark. The
only allowed source in this experiment is `synthetic-optics-v1` with an explicit
synthetic marker. Real sources return a dated unsupported-source reason even
when their metadata look complete. Synthetic arcseconds are not a mapping of
ECCC SEEI categories to arcseconds. Cadence flags exercise gating only; they do
not establish any real feed cadence.

For M3.6.4, consume each field's coverage and reasons separately and preserve
method applicability. Do not display a suppressed value as guidance or turn
missing data into an observing failure. Remaining gaps: real decoded payload
validity and cadence, spatial coverage, wavelength/zenith normalization,
provider eligibility, measured local calibration, and full-session coverage.
Only one instant is checked here; upstream session assembly remains necessary.

This work made 0 external requests, transferred 0 external bytes and spent $0.
There is no refresh job or deployment. Small synthetic JSON and code are retained
in Git indefinitely; no raw provider payload or private coordinates are stored.
