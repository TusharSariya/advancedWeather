# Satellite comparison laboratory (#377)

Evidence date: 2026-12-22. Local simulation only. No real satellite imagery, geographic registration, measured skill or calibrated probabilities.

Open Explorer panel → Satellite laboratory at `/?offline=1`. The observation toggle and two synthetic forecast validities belong to this laboratory. They do not alter the real provider clock or the original M2 explorer clock. Forecast run remains 2026-12-23 00:30 UTC; validity switches between 02:30 and 03:30 UTC. These illustrative cloud percentages are raw fixture values, not success probabilities.

## Procedure and observed results

The small retained scan fixture is in `poc/map/web/src/extensions/m3-satellite/model.ts`. Acquisition start/end and complete receipt are separate UTC instants; issue/release are unknown. Display uses America/St_Johns. At 22:00 local on December 22 (01:30 UTC December 23), the scan ending 01:20 and received 01:24 is ten minutes old. The scan ending 01:25 is delayed until 01:33 and cannot appear earlier.

| Action | Expected and actual |
| --- | --- |
| Seek to second forecast validity | Same earlier scan and acquisition date; cutoff unchanged |
| Switch observation off | Synthetic forecast returns with original run and selected validity |
| Remove eligible earlier scan | Empty schematic, named receipt gap, overhead/direction unavailable |
| Advance cutoff to 22:03 local | Delayed scan now eligible |
| Advance cutoff to 22:21 local | Expired scan cleared; reason displayed |
| Compare overhead and 10° direction | Illustrative overhead cell; direction withheld for unknown height/registration; forecast clock unchanged |

This provides the #357 earlier/delayed/gap interaction trace at 22:00 local. Motion is explicitly withheld: the UI schematic is not a registered image pair. The [scan indexing experiment](../scans/README.md) and [motion experiment](../motion/README.md) retain their separate algorithmic evidence. The view does not claim their artificial pixel grids have geographic registration or consume them as provider observations. Compared with the [M2 walkthrough](../../m2-walkthrough/README.md), this adds observation eligibility and expiry explanations in an isolated panel. The production observation adapter, native imagery, real coverage, height retrieval, operational refresh and field validation remain unresolved. A combined epic integration report is outside this issue's permitted paths.

## Offline reproduction

From the repository root:

```sh
npm ci --offline --prefix poc/map/web
python3.14 -m venv poc/map/server/.venv
uv pip install --offline --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
node --experimental-strip-types --test poc/map/web/src/extensions/m3-satellite/model.test.mjs
npm --prefix poc/map/web run build
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/m3-satellite/playwright.config.ts
git diff --check
```

Actual results: three model tests and two Chrome browser tests passed, at widths 320 and 1280 with all non-loopback requests denied. Browser tests cover forward seeking, toggle restoration, delayed receipt, missing/expired clearing and no horizontal document overflow. Production TypeScript/Vite build passed (existing large-bundle warning). Python 3.14.3, TypeScript 7.1.2, Vite 8.4.5, Playwright 1.66.1. Dependencies came from local offline caches. Requests to external services: zero; downloaded bytes: zero; cost: $0. No refresh, deployment or imagery retention. Small synthetic metadata and tests retained in git; browser outputs are disposable local artifacts. No CSV changed.
