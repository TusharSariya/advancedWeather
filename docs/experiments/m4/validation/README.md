# Fictional validation sandbox (#473)

Local-only implementation, 2026-12-22. No field data, host identifiers, images,
recording or forecast-skill evidence. Inputs are opt-in fictional dictionaries;
real/raw records are explicitly rejected. The [#38 camera proposal](../../38-paired-camera-plan/README.md)
provides the two-second conservative clock pairing bound and 90-day maximum
label retention. No camera pilot or collection is authorized by this component.

## Procedure and measured result

From repository root:

```sh
PYTHONPATH=poc/map/server python3 -B -m unittest discover -s poc/map/server/m4/validation -v
python3 -B docs/experiments/38-paired-camera-plan/check.py
git diff --check
```

Six unit tests passed on Python 3. No third-party packages are required for the
store tests. The optional read-only FastAPI extension uses the existing server
runtime. `/api/extensions/v1/m4_validation/quality` returns an empty, unknown
quality view on loopback, with no automatic fictional or real import. Query
parameters are rejected without reflection. The Python Store API is the opt-in
fictional import path; there is deliberately no HTTP write route.

One coastal camera record leaves inland, visual and telescope results unknown.
Adding the matching inland record produces one paired slot and one event, not
two independent events. Late receipt is excluded at the historical cutoff;
expiry, deletion and withdrawal remove records. Withdrawal blocks reimport for
that subject for the lifetime of the store. Stale/dew/unknown clock and separate
event examples produce zero paired slots. Instrument, camera, visual and
telescope outcomes remain distinct. These are fixture results, not observations.
Baseline #38 supplied planning examples only; this adds executable lifecycle
controls and a safe derived view without changing the scientific claim.

Every input field is tested with a seeded private marker. Unknown fields,
including a marker-bearing URL, are rejected. Error messages are constant; no
store logging or URL generation exists. Repeated identical imports reuse the
existing record; repeated exports are byte-identical. Tests disable socket
creation during import/export. Requests, transferred bytes and spend are zero;
there is no refresh job, cloud access or campaign write. Fictional examples are
repository-authored; no external data rights are exercised.

## Protection and remaining gaps

The local store is process-private memory only: no filesystem persistence,
backups, raw payload log or export file is created. Closing the process discards
records and withdrawal tombstones. Retention removes expired records on view;
this is not an unattended retention scheduler. Exports contain only fixed
vocabulary quality/outcome aggregates, never record IDs, subjects, event IDs or
precise times. Do not use this sandbox for real participants: encrypted storage,
authenticated operator access, durable withdrawal, copy deletion confirmations,
consent signatures, full sensor calibration and clock synchronization provenance
remain unimplemented and require separate authorization. Existing server access
logging may log user-supplied URLs; no personal values should be sent to it.

Pairing is per event and modality with unique reciprocal matches; ambiguous
matches are unknown. Event independence is supplied by fictional input, not
estimated. The fixed UTC fixture is December 22 2026 21:30 America/St_Johns;
it does not reproduce a total-cloud measurement. No percentage, forecast
calibration, field reliability or real capture acceptance is claimed. Handoff
to M4.9.2 must keep these gaps visible.
