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
