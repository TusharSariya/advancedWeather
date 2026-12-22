# SatWeave historical archive inspector

Issue #506, parent #455. Checked 2026-12-22. Incremental spend: $0. No provider reads, uploads, deployment or new data collection.

## View and behavior

Open Source catalogue, select **Inspect local catalogue**, expand **SatWeave**, then **Open source view**. The panel offers a UTC archive date, a keyboard-operable half-hour strip and a native named-band request. Requests also display America/St_Johns local time. The date intentionally starts empty: there is no retained observation to select by default.

The documented 2016–2025 half-hour archive is distinguished from the 2026 onward hourly product. Outside dates show a gap, unsupported band syntax shows an unavailable explanation, and in-range requests state that coverage and band remain unverified. No value is substituted for a missing record. The example band name and kelvin description come from the existing local contract, not a live measurement. Grid cells, units of a requested record, version, composite method, quality, uncertainty, receipt and age stay explicitly unavailable.

The panel subscribes to the selected site and the real provider clock without mutating either. The requested archive time is separate from the forecast and from the unavailable native GOES observation timestamp. Unmount removes the view, listeners and subscriptions. Reopening starts a new request; no stale value survives. This panel performs no fetch and creates no alternative cache.

## Evidence

Local inputs: [source review](../../../source-satweave/README.md), [native contract](../../../source-satweave/cloud-storage/README.md), and its explicitly synthetic native example. No synthetic pixel values enter this UI.

Commands from the repository root:

```sh
npm ci --offline --prefix poc/map/web --no-audit --no-fund
npm run build --prefix poc/map/web
python3.14 -m venv poc/map/server/.venv
uv pip install --offline --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
PYTHONPATH=poc/map/server python3 -B poc/map/run.py --port 49506
# In a separate terminal:
node poc/map/e2e/m4/ui/source-09/check.mjs
git diff --check
```

The TypeScript/Vite build passed with the existing bundle-size warning. Browser checks passed at 320 and 1280 pixels with external traffic blocked before navigation. Both sizes exercised actual catalogue navigation, missing input, supported-date missing-record state, keyboard advancement to 00:30 UTC, both archive boundary gaps, malformed band handling, unchanged forecast text, back navigation, remount reset and page/panel overflow. Zero external requests were attempted, including repeat visits. These are offline behavior checks, not field observations. The clean-start test had no retained forecast package; it verifies clock separation in the unavailable state, not real forecast pixels or a successful imagery comparison.

## Acceptance and handoff

The discoverable historical request UI, gap handling, keyboard navigation, responsive layout, local-only behavior and cleanup are implemented. No qualified retained SatWeave record or public local SatWeave reader is available to this component. Its positive record-rendering and real band/cell/units check remain open; this UI does not claim cache ingestion or replay of satellite imagery. Source readiness #466 must supply a qualified reader and samples with full provenance before that path can be connected. A native GOES sample with a separately verified observation time is also needed for the overlap comparison. No new API or invented record schema was introduced in this UI-only scope.

Hand off navigation and retained real-background integration to #474. Hand off real imagery, two-site cell checks, full receipt/availability qualification, real-forecast preservation and zero repeat download verification with qualified cached imagery to #475. Keep #506 and the scientific gates open. The change is isolated to the source component and its test/report and can be reversed without altering the cache or other layers.
