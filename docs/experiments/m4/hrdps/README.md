# HRDPS overlapping weather acquisition (#462)

2026-12-22: operator preparation only; no new live capture yet. Retained M3 total-cloud regression rerun in a temporary copy with network denied; see [results](m3-regression.json). Original store unchanged. No new provider requests, bytes or cost. Not measured forecast skill.

Official [field table](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/assets/csv/HRDPS_Variables-List_en.csv) and [file convention](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_hrdps/readme_hrdps-datamart_en.md) reviewed on this date. Only total cloud is listed: low/middle/high cloud coverage remains unavailable. Temperature/dew point/relative humidity at 2m and speed at 10m are instantaneous; total precipitation is qualified only if GRIB confirms initialization-to-valid accumulation. VISLFG/VISIFG remain quarantined under #22/#374. No dew-point-derived fog flag.

Offline plan: `PYTHONPATH=poc/map/server /tmp/m3-368-env/bin/python -m m4.hrdps`. Fifteen exact URLs, 20261222 00Z leads 024–026, maximum 8 MiB per object, 120 MiB aggregate, 180 seconds in one shared-ledger product session. No retries, redirects, discovery or directory polling. TCDC is never reacquired. Shared controller preserves its meaningful User-Agent and $0/free-only checks. Raw whole-grid files are expected; larger responses are rejected. Operator must review retained terms, provide explicit rights JSON and fixed expiry outside Git before `--live --rights PATH --expires UNIX_SECONDS`. Only root executes this command.

Each response is qualified before proceeding; partial successful raw objects remain in the local cache with original receipt/digest and may be replayed. A failing sequence has no complete result and cannot qualify a run. Release remains unknown, distinct from initialization/receipt/valid time. Default planning and decoding have no fetch path. Raw cache entries are not display-qualified. Derived API schema integration, full real point/grid validation, stale/missing fixtures, actual transfer accounting and retention evidence remain open until capture/review.

Tests: `PYTHONPATH=poc/map/server /tmp/m3-368-env/bin/python -m unittest m4.hrdps.test_hrdps`. Two tests cover zero-fetch deterministic plan and malformed messages. ecCodes is loaded from the existing M3 environment; no dependency installation.

## Root capture and offline replay

The root operator subsequently performed the single approved session. Read-only worker verification found 13 retained raw objects totaling **34,229,625 bytes**. Twelve qualify: TMP, DPT, RH and WIND at all three hours. APCP at 024 has category 1/number 8, surface, accumulation 0–24 and correct timestamps, but ecCodes reports `units=unknown`; it is quarantined. Acquisition stopped there. APCP025/026 are absent; no retry or additional network activity is permitted. This run remains incomplete.

[Real replay evidence](capture-replay.json) records original receipt times, digests, decoded metadata and public town cell values. Nearest-cell ecCodes lookup matches direct scan-array extraction for every qualified frame. All use the M3 native indices 2552475 and 2494042, demonstrating unchanged registration at the two anchors. This does not validate every continental cell or establish forecast skill. Kelvins remain kelvins; no precision improvement is implied by displayed decimals.

Reproduce without network or new acquisitions:

```sh
PYTHONPATH=poc/map/server /tmp/m3-368-env/bin/python -m m4.hrdps.replay
PYTHONPATH=poc/map/server /tmp/m3-368-env/bin/python -m unittest m4.hrdps.test_hrdps
```

The operator alone may append `--project` to create two-cell derived display entries for #459. Source `hrdps`, region `public-town-cells`, revision `m4-weather-v1`; field and level retain the raw identity. Projection preserves original source receipt in its payload and records a new local complete receipt conservatively; it cannot backdate availability. The worker has **not** run projection. Raw cache reads reject expired/corrupt entries and never fetch replacements. Missing and malformed synthetic cases are separate from real evidence.

The `HRDPS weather layers` Explorer panel queries the local #459 SQLite-backed API at runtime with field selector, legend, both town values, native coordinates/indices and UTC/local time linked to the existing forecast selection. Select a retained hour in Provider forecast, then open this panel. Unknown/outside hours show unavailable. The panel uses a current explicit query cutoff, displays its value, and rejects missing/expired/invalid API data without static fallback. The committed JSON is evidence only. Its own hour selector also updates the Forecast clock when that hour exists. No map overlay or invented cloud layers. Browser interaction automation remains outstanding; TypeScript/production build passed using offline locked dependencies, with the existing large-chunk advisory. Five scoped Python tests passed.

Rights/retention: source attribution is displayed. Raw data remain in the external campaign cache, governed by root-reviewed rights and each entry's fixed expiry; replay does not extend raw retention. Only public illustrative point summaries and metadata enter Git. This issue does not introduce a provider or relax terms; original source-intake audit dates are preserved. Actual provider cost was $0 under root-reviewed public-service access. No refresh schedule exists. Shared ledger/controller remains authoritative for request admission, wall time, campaign totals and retention; this report independently verifies stored bytes, not full transport accounting.

## Regional sample display

The retained regional reader exposes 165 native cell centers across 46.8–48 N,
54.2–52.6 W for each of TMP, DPT, RH and WIND at leads 24–26. It samples every
fourth native row and column, preserving values without interpolation. The map
uses blue through amber with the selected frame's numeric range and native units.
Town comparison and selection remain available. Missing or masked samples have
no dot. Changing field or hour clears the prior overlay.

The read-only endpoint checks source integrity, expiry, run, field, units and
receipt cutoff before serving a small derived record. It never acquires or decodes data. An explicit
operator runs `PYTHONPATH=poc/map/server python -m m4.hrdps.regional --project`
using the existing ecCodes and NumPy environment. This writes twelve local
projections bound to source digest, key, rights, expiry and original receipt.
HTTP runtime needs neither optional dependency. A missing projection leaves
the town comparison available. Tests project only into a temporary SQLite copy.

Reproduce all twelve retained frames and reject precipitation and an early
cutoff with `PYTHONPATH=poc/map/server python -m m4.hrdps.check_region` in that
environment. Five focused HRDPS tests and the web build pass. Browser checks
are in `poc/map/e2e/m4/hrdps/check.mjs`, with BASE_URL set to the local server.
No new requests, transfers or spending occurred. This sampled display does not
supply full-resolution regional polygons. Precipitation, fog, cloud sublevels
and the WN3 overlap remain open for #474 and #475.
