# M3 source record v1 (#363)

Evidence date: 2026-12-22. Synthetic fixtures only; no measured forecast skill,
provider coverage or field observations. Python 3.15.2, standard library and
system IANA timezone database. No external requests or bytes, $0 cost, no
scheduled refresh. The small synthetic fixture is retained in Git indefinitely.

Run from the repository root:

```sh
python3 -B -m unittest poc.map.server.m3.schema.test_schema -v
git diff --check
```

Expected and actual: seven tests pass. JSON round trips preserve 0% separately
from a masked null with its missing reason. UTC 2027-01-10T01:30:00Z displays
2027-01-09 in America/St_Johns. Unsupported versions, missing units, site
substitution and obsolete generations are rejected. Null complete receipt and
receipt after cutoff exclude a record from a frozen decision.

## Contract and downstream handoff

Implementation: `poc/map/server/m3/schema/__init__.py`. Public functions are
`validate_record(record, expected_site=None)`, `eligible_for_cutoff(record,
cutoff)`, `validate_envelope(envelope, expected_identity, generation)` and
`display_date(valid_utc)`. Validators return the original dictionary or raise
ValueError; callers should copy before mutation. No shared M2 contract changes.

The [fixture](synthetic.json) enumerates required source record properties.
All timestamps are explicit UTC Z strings; run, issue, release, full receipt
and validity stay separate. Null full receipt is unknown, never release time.
Revision and member are opaque preserved identities. Site coordinates use
EPSG:4326. Grid includes ID, CRS and geometry description; level includes type,
numeric value and units. A true mask requires null value and a reason. Hash
is an opaque retained-object digest identifier, not a computed or verified
checksum. Content integrity verification remains the package consumer's job.

The UI envelope contains schemaVersion, identity, generation, frameStatus and
records. Identity has exactly scene, scenario, source, site, target, cutoffUtc,
validUtc. Generation is a nonnegative integer equal to the active request.
frameStatus is ready, missing or quarantined. Ready requires records; every
included record must match source/site/time and be received by cutoff. Use
expected_site to compare the complete requested coordinate identity before
assembling an envelope. Empty missing/quarantined envelopes carry no invented
values. Consumers must retain all member and revision identities and freeze
selected record identities; this validator does not choose a revision.

## M2 field mapping

“Supported” below means representable and unit checked in the synthetic schema,
not verified real source coverage. No field is absent or quarantined at the
schema layer. Provider adapters must independently mark unsupported coverage or
semantics missing/quarantined; this table grants no provider qualification.

| Field | Units | Schema status |
|---|---|---|
| cloud_low | % | supported |
| cloud_middle | % | supported |
| cloud_high | % | supported |
| cloud_total | % | supported |
| fog | flag | supported |
| smoke | flag | supported |
| visibility | km | supported |
| temperature | °C | supported |
| dew_point | °C | supported |
| relative_humidity | % | supported |
| precipitation | mm/h | supported |
| wind_east | m/s | supported |
| wind_north | m/s | supported |
| transparency | index 0–1 | supported |
| seeing | arcsec | supported |
| aerosol_optical_depth | 1 | supported |

Each record has independent validity, mask and unit. Flag values are numeric
0/1, never truthiness-coerced. Grid parsing, spatial intersection, provenance
rights, provider-specific levels, hash verification, duplicate/revision
selection, real receipt history and measured calibration remain unverified.
This local proposal does not wire the production map or replay. Downstream
SQLite and adapter work can consume the dictionary interface without network
or third-party dependencies. Newfoundland date conversion requires installed
IANA timezone data; a missing database fails explicitly.

Review hardening: UTC requires a complete ISO date/time with seconds and Z;
date-only strings fail explicitly. Envelope versions must be exact integers.
Both value and missingReason keys are mandatory, including nulls. Missing and
quarantined envelopes must have empty records, preventing stale readings from
leaking through a non-ready frame. Release may be explicitly null when provider
publication time is unavailable. Actual full receipt remains the availability
upper bound and cutoff gate; it never fabricates publication time from
Last-Modified. A known receipt cannot precede issue or a known release.
These cases are covered by two additional passing tests.
