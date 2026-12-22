# Minor planet orbit UI

Issue #519, parent #455. Checked 2026-12-22. Incremental cost $0.

Open Source catalogue → Inspect local catalogue → Minor Planet Center → Open source view. Enter a designation and choose either observer site. Inspect orbit readiness explains the missing native solution. The map forecast time remains visible in UTC and America/St_Johns. No position, orbit age or uncertainty is fabricated.

The [MPC source review](../../../source-mpc/README.md) retains synthetic envelope experiments only. No numerical ephemeris interface or qualified native orbit is available. Consequently real position reproduction, solution version switching, stale-element rejection and frozen historical replay remain open. The view withholds precise tracks and lists the required native epoch/time scale, reference system, uncertainty, arc, revision, receipt and propagation window.

Production build and offline Chrome checks passed at 320 and 1280 pixels. Checks cover actual catalogue navigation, keyboard activation, invalid and changed designation, unavailable solution, shared observer selection, preserved forecast slider, overflow and cleanup. Zero external requests were observed.

Run the local launcher on port 49519, then run:

```sh
npm run build --prefix poc/map/web
BASE_URL=http://127.0.0.1:49519 node poc/map/e2e/m4/ui/source-22/check.mjs
```

Hand off shared Sky navigation to #474 and combined release verification to #475. Keep #519 open for the real orbit evidence.
