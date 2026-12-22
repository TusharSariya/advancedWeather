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

## Coherent derived scenario

The generator translates every #385 optical timestamp by the same offset,
preserving issuance, receipt and half-open validity. Target and on-time readiness
are December 22 at 22:00 America/St_Johns (December 23 01:30 UTC); delayed
readiness is 23:10 (02:40 UTC). The common optical cutoff is 01:00 UTC.
The new labelled synthetic aurora point retains #386's one-hour issue-to-target
and 70-minute target-to-delayed-readiness offsets. At exactly 22:00 it supports
only that point; at 23:10 its coverage has expired. It cannot support an interval.
Jupiter is freshly calculated with #387 position() at each identical instant and
town; no retained angles are relabelled. Both illustrative town anchors are
available. Town and instant remain fixed when the observing method changes.
Optical fixture spatial eligibility remains unverified at either town.

Expected and actual: transparency 0.8 remains independent of expired seeing at
22:00; delayed setup also expires transparency. Aurora transitions from exact
point support to expired. Missing geometry suppresses only target-dependent
guidance. Unsupported seeing suppresses that field without source substitution.
Browser checks verify method switches retain the town and local instant, then
verify the 22:00 point against 23:10 readiness at both responsive widths.
This is a coherent fixture integration for #360, not field observations or a
full-session recommendation. Route/access, useful duration and real feeds remain
unverified. Geometry is generated; condition records are synthetic; neither is
calibration evidence.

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
