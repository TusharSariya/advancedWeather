# NRCan terrain source UI (#527)

Part of #455. Catalogue → Inspect local catalogue → NRCan HRDEM and LiDAR → Open source view opens Terrain coverage. Select St. John’s or Whitbourne, change the direction with the keyboard, and inspect the bearing cursor on the separate PVGIS coarse horizon profile. The geographic anchor arrow follows true-north bearing on the map, including map rotation. Clicking it focuses the direction control. Town changes preserve shared forecast/time state and update the shared site selection.

The retained St. John’s NRCan pair is ground 1.4186140298843384 m and surface 12.282443046569824 m, CGVD2013, item NRCAN-St_Johns_2020_2-1m, native resolution 1 × 1 m. The exact EPSG:3979 centre-cell footprint and source metadata remain inspectable. The marker locates the query anchor, not a reprojected cell polygon. Subpixel position is unknown. Whitbourne explicitly has no paired NRCan cell. PVGIS is separately labelled nominal 90 m with unknown vertical datum and uncertainty; the moving cursor does not create a high-resolution directional horizon. Observer-height arithmetic is hypothetical and does not adjust PVGIS.

## Verification

Run from the repository root:

```sh
npm ci --offline --prefix poc/map/web --no-audit --no-fund
npm run build --prefix poc/map/web
PYTHONPATH=poc/map/server python3 -B poc/map/run.py --port 49527
# In another shell:
BASE_URL=http://127.0.0.1:49527 node poc/map/e2e/m4/ui/source-30/check.mjs
git diff --check
```

Observed on 2026-12-22: production TypeScript/Vite build passed; Chrome checks passed at 320 and 1280 px. The tests open the actual catalogue entry, exercise both towns, use the direction keyboard control through north, verify the marker focuses that control, hide profile and marker on synthetic missing/stale checks, restore retained evidence, verify no horizontal overflow and remove the marker on navigation. All nonlocal browser requests are blocked and counted; zero attempted external requests at either width. Retained values are bundled local evidence and no provider requests or new acquisition occur. Synthetic adverse modes test withholding only; they are not provider observations.

## Handoff and remaining evidence

#474 can verify this existing Terrain coverage panel through shared navigation. #475 should rerun the source test with the integrated release. No new collection, billing or deployment; incremental cost $0. Retained ground/surface evidence is unchanged. High-resolution surrounding sections, buildings, trees, obstruction clearance, uncertainty bounds and Whitbourne paired coverage remain unavailable. This UI work does not satisfy those scientific/source gates or claim a panorama. Reverting the component and focused test/report reverts the change.
