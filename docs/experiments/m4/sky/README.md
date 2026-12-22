# M4 dated sky geometry (#469)

Offline implementation checked 2026-12-22. The M4 explorer panel shows exact
Jupiter samples for both public anchors with UTC controls and America/St_Johns
labels. The M3 reference button selects December 22 21:30 NST; geometry is
unavailable at that instant. No extrapolation or invented Sun/Moon/events.

Inputs: [retained #18 evidence](../../18-jupiter-track/README.md), including
native Horizons receipts and tracks. Existing strict track parser is reused.
Independent ephemeris software remains unverified: frozen displayed reference
comparison is not an independent dynamical model. Baseline angles unchanged.

The #458 Cache stores imported records in a process temporary SQLite directory,
retained at most one hour and removed at shutdown. This is not campaign storage.
Source receipt, unknown release/first availability, validity and local cache
import receipt remain distinct. NASA/JPL public-data attribution and rights
reference are retained in the input evidence. No new provider or acquisition.
Remote requests: 0; remote bytes: 0; cost: 0. Reads never refresh remotely.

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

Remaining acceptance gaps: browser mobile/desktop and keyboard execution has
not yet been performed. Controls use native labels, buttons and visible focus.
No satellite elements are ingested, so stale-element geometry is unavailable;
a stale-element numerical rejection test is not claimed. Sun, Moon and event
capture and independent geometry validation remain open under offline scope.
