# WeatherNext summary normalization (#378)

Evidence date: 2026-12-22. Local synthetic experiment only. Python 3.15.2,
standard library and system IANA timezone data. No external requests, transferred
bytes, spending, deployment or scheduled refresh. Fixture retained in Git
indefinitely; no provider data retained.

Inputs: [synthetic.json](synthetic.json), eight decoded rows representing two town
anchors, two UTC times and two statistics. These are illustrative point values,
not verified provider grid cells. This extends the retained
[#197 comparison](../../wn3-summary-comparison/README.md); its historical audit
remains unchanged. Unlike that mean/median comparison, this fixture defines
spread specifically as standard deviation. Real WeatherNext standard-deviation
field names, availability and units have not been checked or accessed.

Run from a clean checkout at repository root:

```sh
python3 -B -m unittest poc.map.server.m3.statistics.test_statistics -v
git diff --check
```

Procedure: normalize local rows, then reverse both coordinate tuples and row
order and normalize again. Compare keyed outputs. Fraction means and standard
deviations convert to percent by multiplication by 100 (standard-deviation
values are percentage points). Expected and actual: four tests pass. At UTC
00:00 and 01:00 on 2027-01-10, St. John's means are 40,40 and Whitbourne means
60,60; spread is 10,20 at each town. All dates display 2027-01-09 in
America/St_Johns. Both coordinate orders give identical eight records.

Negative cases reject mixed source runs, pressure levels, ambiguous units,
member labels, unknown and late complete receipt, inconsistent lead, unknown
coordinate order, undefined spread semantics, nonfinite values and duplicate
keys. Null with reason remains unknown, distinct from zero. No remote-store
client or remote-access path exists.

## Interface and contract limits

`poc.map.server.m3.statistics.normalize(rows, expected_run, cutoff)` accepts
already decoded local dictionaries and returns a new summary envelope, or raises
ValueError for incompatible input. Envelope coverage is `summary-only` and
`fullMemberCapability` is false. There are no member IDs or trip odds. Rows
retain statistic, level, units, resolution, source run, lead, issue, release,
complete receipt and validity separately. Unknown release stays null. Complete
receipt must be known and no later than cutoff. Coordinates use explicitly
labelled lat/lon or lon/lat order and must match the illustrative town anchors.
This is a point-array exercise, not interpolation or nearest-grid selection.

The [#363 contract](../schema/README.md) field `cloud_total` and percent units,
level and time semantics are compatible concepts. Its required member identity
makes summary rows intentionally incompatible with member records and ready
member envelopes. No placeholder member is invented and no shared schema changes
are made. Grid identity, revision, retained-object hash, real selected centers,
all other weather fields and all coherent trajectories remain unsupported.

Handoff to M3.4.3: consume this separate envelope as descriptive summaries only;
keep full-member fallback disabled. Eight synthetic samples test normalization,
not calibration, forecast accuracy, measured skill, spatial fidelity or joint
probabilities. Partial arrays are allowed and do not imply window completeness.
Production requires separately verified statistics semantics, real grid metadata,
availability history, entitlement, bounded transfer costs and missing-window
policy. No live SDK, storage wire format, real source coverage, latency or cost
claim is established by this fixture.
