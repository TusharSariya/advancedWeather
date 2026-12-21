# Local instrument interfaces

Checked 2026-12-21 for #96 and #50. Handoff to #38 and #39. Recommend a fictional manual record as the baseline until actual device models, clocks and calibration are established. No remote endpoint is assumed by the issue. These are local file and serial candidates. There is no verified HTTP service to describe with OpenAPI.

[Schema](record.schema.json), [fixture](fixture.json), [reader](recipes.py), [proof](proof.py) and [routes](routes.csv) define the synthetic local record. Each device remains independently identified. All data are invented. Camera detection, visual report and telescope image quality have separate measurement types.

| Route | Native shape and client | Gap |
|---|---|---|
| Manual JSON | Versioned local object with device, measurement, UTC start/end, receipt, revision, calibration, health and value | Proposed record, requires human clock and consent review |
| Camera FITS | HDU list, header cards and N-dimensional arrays. Astropy fits.open(path) returns HDUList with header and data | Camera-specific time, exposure, gain, orientation and calibration keywords require device documentation |
| Weather archive | WeeWX archive database has dateTime, usUnits and interval plus configurable observation columns | Hardware driver and chosen schema must be pinned. SQL null is missing. Unit system must be resolved before conversion |
| Photometer | SQM-LU local serial reading response, retained verbatim with host receipt | Device serial identity, calibration and acquisition interval must be recorded independently |
| Telescope FITS | Astropy reader with separately declared image-quality measurement | Pixel statistic alone cannot certify visual observing success |

The [Astropy FITS guide](https://docs.astropy.org/en/stable/io/fits/) documents header and array access. Suggested local pseudocode is `with fits.open(path) as hdus`, retain each header and copy each required array before closing. Preserve dimensional order, scaling and masks. No camera is assumed to produce FITS. The [Astropy repository](https://github.com/astropy/astropy) provides maintenance evidence and BSD licensing. The retrieved guide identifies version 8.0.3. Installed-version fidelity remains untested.

The [WeeWX 5.1 database guide](https://weewx.com/docs/5.1/custom/database/) and [maintainer repository](https://github.com/weewx/weewx) provide archive and schema evidence, with GPL-3.0 licensing. Use a read-only SQLite snapshot and Python sqlite3 for a bounded SELECT after inspecting the actual schema. dateTime is Unix time, interval describes the archive interval, and usUnits determines interpretation. Column presence varies by schema. Driver support, interval semantics and sensor quality require verification for the chosen installation. Local database access has no HTTP pagination, credentials or service quota. Iterate bounded rows and preserve nulls.

The [SQM-LU manual version 20260924](https://www.unihedron.com/projects/darksky/cd/SQM-LU/SQM-LU_Users_manual.pdf) documents UDM and serial examples. An rx reading has marker r, magnitude per square arcsecond, frequency Hz, period counts, period seconds and temperature Celsius, ending CRLF. The committed parser tests a synthetic line. Zero magnitude marks saturation. The response lacks an acquisition timestamp. Averaging and freshness require separate interpretation. Prefer UDM for acquisition pending its licence and export verification. No supported Python product SDK was established from this manual. Serial runtime, firmware compatibility and calibration remain untested.

## Local record contract

The schema requires record_version, device, measurement, start, end, received, revision, health, clock_error_s, calibration and value. Null receipt, calibration or clock error means unknown. Device identifiers are fictional. start/end delimit UTC observation intervals. clock_error_s is a nonnegative uncertainty bound. The fixture policy accepts at most one second solely for testing. Value can be a number, string or null, with unit retained. A failed sensor returns unknown. Neither availability nor a zero value establishes a clear sky. Invalid timestamps or reversed intervals fail parsing. No network errors or pagination apply. Truncated serial records fail. Never retry calibration-changing commands automatically.

For #16, start/end map to validity, received is adapter-generated first receipt, device and revision preserve record identity, and calibration is a referenced revision. Publication and issue times are unknown for these local observations. Member is inapplicable. Preserve raw timestamps and a measured clock correction separately before claiming corrected UTC. A later revision cannot enter an earlier replay. No local record alone supports the two-hour future target.

| Dry workload | Requests | Bytes and compute | Cost and rights |
|---|---|---|---|
| One local lookup | Zero network, one file/database read | B bytes read, selected b returned, parse CPU unknown | Local disk/compute rate unknown |
| Thirty daily lookups | Zero network, thirty reads | 30B read and 30b selected | Currency and rate unselected |
| Seven-day retention | Zero network | 7B plus calibration and headers | Image retention can dominate metadata |

Hardware purchase, maintenance and operator time are additional unknowns. No registered/free/paid cloud tier applies to this local scope. Network egress is zero for the fixture. Quota reset and overage are inapplicable. Disk exhaustion or unavailable primary requires abstention or a correctly labelled manual observation. Device software licences do not establish consent to publish private images or logs. No private payload is included.

Run `python3 -B docs/experiments/source-instruments/proof.py`. Use the shared validation environment for `python -B docs/experiments/source-instruments/validate.py`. Expected and observed results pass simultaneous identity, health, clock uncertainty, measurement separation, late and unknown receipt, outage and malformed serial tests. Real FITS, SQLite, serial interoperability, device clocks and calibration remain unverified. Device-specific documentation and a permitted field trial could change the candidate selection.

## Pilot availability recommendation

Keep the synthetic manual baseline and defer the four device candidates pending field verification. All five are observational context with no two-hour forecast horizon. See [availability and archive limits](availability.md) and [route dispositions](dispositions.csv). The offline proof also checks recommendation integrity and two-site receipt-aware replay.
