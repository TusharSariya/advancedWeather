# Fictional validation sandbox (#473)

Local-only implementation, 2026-12-22. No field data, host identifiers, images,
recording or forecast-skill evidence. Inputs are opt-in fictional dictionaries;
real/raw records are explicitly rejected. The [#38 camera proposal](../../38-paired-camera-plan/README.md)
provides the two-second conservative clock pairing bound and 90-day maximum
label retention. No camera pilot or collection is authorized by this component.

## Procedure and measured result

From repository root:

```sh
PYTHONPATH=poc/map/server poc/map/server/.venv/bin/python -B -m unittest discover -s poc/map/server/m4/validation -v
python3 -B docs/experiments/38-paired-camera-plan/check.py
git diff --check
```

Nine unit/API tests passed on Python 3.14.3, including CLI opt-in and lifecycle across restarts. Store tests use the standard library; API checks use the existing locked FastAPI/httpx environment. The optional read-only FastAPI extension uses the existing server
runtime. `/api/extensions/v1/m4_validation/quality` reads `M4_VALIDATION_STORE` on loopback; missing configuration remains unavailable. It never imports records. Query
parameters are rejected without reflection. The CLI requires `--opt-in-fictional` and seeds only built-in fictional records. There is no raw file import or HTTP write route. The Validation quality panel reads the aggregate quality and modality outcomes only when its button is pressed.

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

The PersistentStore uses SQLite outside the checkout, requires a private parent directory, and creates a mode-0600 file. It rejects symlinks and serializes access with a process lock. SQLite secure deletion is enabled. Records and withdrawal tombstones survive restarts. The CLI view prunes expired records durably. HTTP GET opens SQLite with `mode=ro`, takes a consistent read transaction, and filters expiry without file writes or creating a lockfile; this is not an unattended retention scheduler. No backups are created. The base Store remains available for ephemeral unit fixtures. Exports contain only fixed
vocabulary quality/outcome aggregates, never record IDs, subjects, event IDs or
precise times. Do not use this sandbox for real participants: encrypted storage,
authenticated multi-user access, copy deletion confirmations,
consent signatures, full sensor calibration and clock synchronization provenance
remain unimplemented and require separate authorization. The isolated browser harness disables access logging and accepts no inputs or private record URLs. The existing shared server can still log arbitrary incoming URLs; never send personal values to it.

Pairing is per event and modality with unique reciprocal matches; ambiguous
matches are unknown. Event independence is supplied by fictional input, not
estimated. The fixed UTC fixture is December 22 2026 21:30 America/St_Johns;
it does not reproduce a total-cloud measurement. No percentage, forecast
calibration, field reliability or real capture acceptance is claimed. Handoff
to M4.9.2 must keep these gaps visible.

## Durable sandbox and browser rerun

Create a private temporary directory with `mktemp -d` outside the checkout, then
use `PYTHONPATH=poc/map/server python3 -B -m m4.validation --store "$DIRECTORY/fictional.sqlite" --opt-in-fictional seed`.
The same command supports `view`, `withdraw --id 1` and `delete --id 2`.
Seeding a previously populated store with changed timestamps is rejected;
use a fresh directory for a fresh experiment. Do not back up this sandbox.

After the repository's offline cached dependency setup and `npm run build --prefix poc/map/web`:

```sh
PYTHONPATH=poc/map/server poc/map/server/.venv/bin/python -B poc/map/e2e/m4/validation/serve.py --opt-in-fictional
# Another terminal:
node poc/map/e2e/m4/validation/check.mjs
```

The harness creates and deletes its own temporary SQLite store and serves the
actual built UI component and API at port 49573. Browser checks passed at 320
and 1280 pixels: two fictional camera records, one paired slot, visual outcome
unknown, marker-bearing query rejected without reflection, zero external
requests. Browser routing blocks nonlocal origins. API access logging is off;
no seeded marker appeared in captured server output. Production build passed
with the existing large-bundle warning. The full map integration and real
participant privacy remain outside this fixture evidence. Node 26.5.0,
Playwright 1.66.1, TypeScript 7.1.2, SQLite via Python standard library.

Read-only review checks additionally verify unchanged database bytes and directory
contents after GET and expired reads, foreign Host/Origin rejection, persisted
row-ID consistency, withdrawal overriding reinserted rows, corrupted private
marker rejection, and lock cleanup after constructor failure. HTTP never creates
a schema or persists deletion. Use the explicit CLI lifecycle commands for
physical deletion. The read snapshot may become stale after a concurrent write;
repeat the user-triggered read to observe the next committed state.
