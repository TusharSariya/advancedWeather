# Station evidence separation (#390)

Evidence date: 2026-12-22. Local synthetic experiment, not measured forecast
skill. Python 3.15.2, standard library and system IANA timezone data. External
requests: 0; external bytes: 0; cost: $0; refresh: none. Synthetic fixtures and
code are retained in Git indefinitely. No raw station or private trip rows added.

## Inputs and procedure

The retained [#17 audit](../../17-visibility-audit/README.md) establishes archive
coverage and limitations, not historical complete receipt. Its evidence date
remains 2026-12-21. Its 1,437 QC-usable visibility hours and missing-row evidence
are unchanged. Raw rows were not retained, so [synthetic.json](synthetic.json)
provides two explicitly synthetic station-times instead of inventing redacted
observations. The tests derive missing-field, no-report and suspect-flag variants.

[Implementation](../../../../poc/map/server/m3/stations/__init__.py) normalizes
one expected station-time. It keeps observation, issue, release and complete
receipt distinct; null means unknown. UTC parsing and local date conversion use
[#363](../schema/README.md), with no shared schema edits. Observation time is the
instant of validity here, not a forecast interval. Town anchors are illustrative
St. John's (47.56, -52.71) and Whitbourne (47.42, -53.55). Spherical great-circle
distance is descriptive, not evidence of site representativeness.

Visibility in metres converts to km while retaining source units. Flags and
station identity survive JSON export/reload. A nonempty quality or record flag
quarantines a numeric value without deleting it. A lower-bound censoring marker
preserves a reporting cap; the adapter does not guess caps from large numbers.
Every supplied field has its own state. Callers must enumerate expected fields
with null values for gaps and expected station-times with reportPresent=false
for no reports; unrequested fields/times cannot be inferred. Other fields retain
their source units without claiming provider-specific normalization.

`partition(normalized_rows, cutoff)` copies departure inputs separately from
later or unknown station evidence. Only present reports with known complete
receipt and observation time at or before cutoff enter departure inputs. Missing
and quarantined fields remain visibly unusable there. Callers must freeze the
returned snapshot; this helper does not persist decisions or select revisions.
Pass normalized rows only. Later evidence never updates the copied departure
collection and no API emits trip labels or converts missing evidence to failure.

## Reproduce and results

From a clean repository checkout:

```sh
python3 -B -m unittest poc.map.server.m3.stations.test_stations -v
python3 -B docs/experiments/17-visibility-audit/proof.py
python3 -B docs/experiments/17-visibility-audit/archive_check.py
git diff --check
```

Expected and actual: four focused tests pass; both retained audit proofs pass.
Zero stays valid; null visibility in a present row is missing_field; 24,000 m
with explicit censoring becomes a capped 24 km lower bound; no report is
no_report. A suspect flag survives JSON reload and remains quarantined. The
second station-time arrives after cutoff and cannot change departure inputs.
Unknown receipt also excludes older archive evidence. UTC 2026-11-01 01:00
has local date 2026-10-31. Failure trace: receipt 00:59 for observation 01:00
raises `ValueError: receipt precedes observation or publication`.

## Evaluation handoff and open gaps

Visibility can support station-local horizontal visibility evaluation after QC,
threshold, censoring and instrument review. Missing visibility supplies no label;
temperature cannot replace it. Neither a capped value nor a nearby airport proves
headland transparency, directional cloud, camera success, visual success or
telescope success. Later station evidence is a proxy collection, not observer
outcomes. The unchanged #17 archive proof reports two corroborated archive
absences and one unchecked gap with no imputed labels.

Real receipt history, provider flag semantics, cap metadata, station lineage,
spatial representativeness, stale-report thresholds, duplicate/revision selection,
production adapters and independent observer outcomes remain unverified. This
helper neither refreshes sources nor claims calibrated probabilities. The M3.7
integration consumer receives the fixture, separate collections and failure case;
production wiring requires its own approved scope.
