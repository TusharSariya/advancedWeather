# Method-specific observing evidence (#388)

Evidence date: 2026-12-22. This offline M2 extension consumes retained #385
optical qualifications, #386 aurora timing and #387 calculated Jupiter positions.
All weather examples are synthetic; positions are approximate calculations.
There is no field validation, verified real feed coverage or measured skill.

Open `/?offline=1`, choose **M3 · Observing methods**. Native labelled controls
provide a compact keyboard-readable experience without graphics. Hold town and
setup fixed while switching visual, camera and telescope methods. Each method
retains its own unknown guidance; transparency never substitutes for sharpness.
Delay setup to expire transparency and aurora. Remove the target track to suppress
its dependent guidance while retaining independent optics. An unsupported seeing
feed explains its suppression without substituting a source.

Inputs remain deliberately separate: optics on January 9 local, aurora January
10, and geometry December 23. The delay control advances each independent test
case, not a common physical trip. Town selection changes only calculated geometry;
optical fixtures assert no spatial coverage. A combined, same-date full-session
trip evaluation remains unverified and is a handoff gap for #360.

## Reproduction

From repository root (dependencies must already be cached):

```sh
python3.14 -m venv .venv-observing
uv pip install --offline --python .venv-observing/bin/python -r poc/map/server/requirements.lock
PYTHONPATH=. .venv-observing/bin/python docs/experiments/m3/observing/generate.py
.venv-observing/bin/python -B -m unittest poc.map.server.m3.seeing.test_seeing poc.map.server.m3.aurora.test_aurora -q
npm --prefix poc/map/web ci --offline --ignore-scripts
npm --prefix poc/map/web run build
(cd poc/map/web && npx --offline playwright test -c src/extensions/m3-observing/playwright.config.ts)
git diff --check
```

Actual: seven upstream qualification tests and two browser cases passed at 320
and 1280 pixels, including method switching, missing track, unsupported source,
expiry, focus and panel overflow. Build passed with the existing large bundle
warning. The first browser run detected an object rendered instead of the raw
indicator value; corrected and both tests rerun successfully. Browser requests
outside loopback are aborted, API responses are locally stubbed as unavailable.
Python 3.14.3; Vite 8.4.5; Playwright 1.66.1; TypeScript 7.1.2.

The deterministic generator preserves qualifications and original source times
in the extension's evidence.json. No network, provider requests, transferred
external bytes, spend or refresh schedule. Small synthetic JSON and code are
retained in Git indefinitely. Real source validity, cadence, receipt histories,
spatial eligibility, target precision, access and equipment calibration remain
open. Unknown evidence is never a failure label or a success percentage.
