# M4 dated sky geometry (#469)

Offline implementation checked 2026-12-22. The M4 explorer panel shows exact
Jupiter samples for both public anchors with UTC controls and America/St_Johns
labels. The M3 reference button selects December 22 21:30 NST; geometry is
unavailable at that instant. No extrapolation or invented Sun/Moon/events.

Inputs: [retained #18 evidence](../../18-jupiter-track/README.md), including
native Horizons receipts and tracks. Existing strict track parser is reused.
Independent ephemeris software remains unverified: frozen displayed reference
comparison is not an independent dynamical model. Baseline angles unchanged.

Static evidence is served read-only from the existing #18 bundle, with SHA-256
content identity and bounded in-memory reuse for both anchors. No filesystem is
opened for writing on import or request. #458 forecast cache keys require an
initialization that astronomy records do not possess, so this uses the approved
read-only bundled-static alternative. Initialization is null; source receipt,
unknown release/first availability and validity remain separate. No invented
forecast initialization or cache receipt is exposed. NASA/JPL attribution and
rights reference remain in the input evidence. Remote requests: 0; bytes: 0;
cost: 0. Retention is the existing version-controlled public evidence lifetime.

Checks run:

```
npm ci --offline --prefix poc/map/web --no-audit --no-fund
npm run build --prefix poc/map/web
python3 -B docs/experiments/18-jupiter-track/proof.py
PYTHONPATH=poc/map/server uv run --offline --with fastapi==0.115.12 python -B -c "from m4.sky import sample; a=sample('st-johns','2027-01-10T00:00:00Z'); assert not a['cacheHit']; assert sample('st-johns','2027-01-10T00:00:00Z')['cacheHit']; assert sample('whitbourne','2026-12-23T01:00:00Z')['status']=='unavailable'"
```

Build passed (existing large bundle warning). Reference proof passed 16 angles,
22 rows, maximum residual 0.048284211 degrees; north wrap, local midnight,
longitude-sign rejection and four malformed/missing cases passed. Cache reuse
and missing date assertions passed. Native inputs preserve API version 1.2.
Default Python lacked FastAPI; offline uv environment resolved this.

Follow-up verification used the real server:

```
uv venv poc/map/server/.venv --offline
uv pip install --offline --python poc/map/server/.venv/bin/python fastapi==0.115.12 uvicorn==0.34.2
PYTHONPATH=poc/map/server python3 -B poc/map/run.py --port 49569
node poc/map/e2e/m4/sky/check.mjs
PYTHONPATH=poc/map/server poc/map/server/.venv/bin/python -B -m unittest m4.sky.test_sky
```

Desktop 1280x900 and phone 375x812 passed using installed Chrome headless:
keyboard Enter activates M3 missing-date and retained-track buttons, native UTC
input stays within viewport, both anchors load, and local date crosses midnight.
Zero external requests were attempted in either run. Phone screenshot was
visually inspected: native datetime focus is visible, panel scroll contains the
long evidence text. The test allows scrolling rather than forcing the whole
panel onto one phone screen. Two static-data tests pass: content hash/reuse,
null initialization, malformed date, missing time and unsupported elements.
The #18 independent frozen-display comparisons, north seam and midnight checks
were rerun and passed; no independent ephemeris algorithm is claimed.

Sun and Moon cannot be added from established installed project libraries:
requirements contain FastAPI/Uvicorn and no astronomy engine; existing target
window code withholds missing ephemerides. No new model or guessed values added.
Satellite inputs are wholly unsupported, including stale elements. This tests
withholding rather than claiming an implemented element-age validator. Additional
real capture and independent dynamical validation remain open under offline scope.

## Bounded Sun and Moon capture preparation

The operator adapter in `m4.sky.capture` fixes four public Horizons queries for
Sun and Moon at the two anchors, December 23, 2026 00–03 UTC at hourly cadence.
It checks free storage rights before I/O and uses the shared cache and ledger.
Limits are four attempts, 65,536 bytes each and 60 seconds in total. Each reply
must have unambiguous length, valid API signature, matching target and geodetic
site, airless UT angles and exactly the four requested instants. Invalid input
stops the sequence. No redirects or retries are implemented.

The root operator's first Sun request stopped on ambiguous transfer metadata.
One attempt charged 65,536 bytes against the transfer allowance conservatively.
Actual response bytes are unknown. Cost was USD 0. The session is stopped and
must not be retried. No qualified Sun or Moon records were retained. Their
existing unavailable display remains correct. Jupiter behavior is unchanged.
The key's first timestamp is a storage partition only. It is not forecast
initialization or actual receipt. A future eligible reader must retain the
cache receipt and distinguish it from the computed valid instants.

Four offline adapter tests cover fixed parameters, cache-before-transfer,
invalid response size, rejected rights and an invalid API envelope stopping
before the next query. Existing sky and Jupiter reference checks pass. Run
`PYTHONPATH=poc/map/server python -B -m unittest m4.sky.test_capture m4.sky.test_sky`
and `python3 -B docs/experiments/18-jupiter-track/proof.py` with server dependencies.
No worker provider calls, dependency additions or spending occurred. #469,
#474 and #475 retain the Sun/Moon evidence gap.

## Inline reference disclosure

The sky panel now provides native expandable reference and time details beside
the retained readout. They describe apparent topocentric airless angles, true
north, assumed 50 m ellipsoid height, UTC and America/St_Johns, receipt versus
valid time and unknown independent IERS precision, with an official manual link.
Opening the disclosure makes no calculation or request and preserves selection.

The production build and offline Chrome checks passed at 320 and 1280 pixels.
Keyboard Enter opens and closes the disclosure without changing the selected
instant or plot. Missing-date and Moon selections remain unavailable. Local
midnight, overflow and zero external requests pass. Rerun with
`BASE_URL=http://127.0.0.1:49469 node poc/map/e2e/m4/sky/check.mjs` against the local
server. No provider access, ledger writes or spending occurred.

## Retained Sun and Moon integration

The authorized fresh root session captured four Horizons responses at 18:11 UTC
on December 22, 2026. Total payload was 25,476 bytes, USD 0, with seven-day
retention. This supersedes the missing Sun/Moon capture finding above. The earlier
failed session remains accounted separately. The worker made no provider calls.

The read-only API validates raw response identity, digest, rights, expiry and
native parameters before exposing four hourly samples per body and site on
December 23 00–03 UTC. No interpolation occurs. Initialization is null. Storage
partition time is never presented as forecast initialization. Receipt, source
version, DE441 model, selected UTC and local time accompany actual values.
At 01 UTC St. John's Sun is azimuth 295.794397961°, altitude −51.743307292°.
Moon is 133.272796724°, 63.505947585°. Whitbourne Moon is 131.664875470°,
63.176515005°. These are provider calculations. Independent physical accuracy
has not been measured. Negative elevations fit within the chart.

Transport now accepts one HTTP chunked encoding with a strictly bounded decoded
read. Exactly-at-limit replies are rejected conservatively. Duplicate framing,
conflicting length, compression, redirects, truncation and oversized replies
stop. A valid HTTP body can be retained for offline qualification before display.
No failed qualification reaches the UI.

Ten sky/transport tests and production build pass. Browser checks at 320/1280
verify real Moon/Sun values, negative altitude, unavailable dates, local midnight,
keyboard disclosure and zero external requests. The existing Jupiter track is
preserved. Reproduce with the sky check command above and
`PYTHONPATH=poc/map/server python -B -m unittest m4.sky.test_capture m4.sky.test_sky`.
Other event/catalogue requirements remain open for #469, #474 and #475.

Review correction handles absent SQLite databases/tables, revoked or invalid
rights and malformed source records as unavailable. Receipt must be timezone-aware
and cannot be in the future. Expiry must be finite and later than receipt.
Eleven focused tests pass. Source-16 and source-17 browser suites plus the sky
suite pass at both widths with no external requests. Out-of-coverage wording
preserves the existing source inspector contract. No additional acquisitions.
