# Site evidence panel (#384)

Evidence date: 2026-12-22. The extension consumes the retained [terrain output](../horizon/result.json), synthetic [lighting output](../lighting/result.json) and [permission fixture](../permission/synthetic.json) directly at build time. Expand each card's keyboard-accessible record disclosure for its dates and provenance. Explicit gaps have a review date. No record is fetched remotely.

The panel preserves active source and UTC while switching illustrative town anchors and heading. Local display uses America/St_Johns. The evidence snapshots retain their original issue, receipt and validity fields; they are not evaluated as a forecast for the active instant. A displaced pin gets no inherited terrain or lighting. Pixel-centre offset and actual terrain margin remain unknown. Trees, buildings, actual glare and real permission remain unresolved. The permission example is a separate synthetic site and is never applied to a town anchor.

## Reproduce

From the repository root, with cached dependencies (tested Node 25, Python 3.14, installed lockfile versions):

```sh
npm ci --offline --no-audit --no-fund --prefix poc/map/web
python3.14 -m venv poc/map/server/.venv
uv pip install --offline --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3.14 poc/map/run.py --port 48384
# In another terminal:
node poc/map/web/src/extensions/m3-site-panel/check.mjs
git diff --check
```

Expected and actual: build passes. Actual local Chrome application passes at 320 and 1280 pixels with non-loopback requests denied and `?offline=1`. Both checks switch site and heading, compare unchanged source/time text, display concurrent expired-permission and missing-sector warnings, reject inherited evidence at a displaced pin, open records by keyboard and check panel overflow. The panel uses inherited colours without overriding M2 night display settings.

The failure selector is an explicitly synthetic presentation trace, not a new call to the Python permission evaluator or an actual expiry of the retained fixture. It demonstrates concurrent warning visibility only. Integrated full-leg expiry and terrain-sector mutation remain unverified in this drawer; the upstream evaluators have their own tests. No field validation, actual observing access, calibrated terrain margin or measured forecast accuracy is established. Full M2 theme visual review remains unverified.

Zero external requests permitted, zero external downloaded bytes, $0 cost, no refresh or deployment. Local app assets and fixtures are served on loopback. Small source records remain in Git; no private points, contacts, imagery or logs were added. No CSV changes.
