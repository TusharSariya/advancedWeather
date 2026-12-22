# Synthetic relief inset

Open Terrain → 3D terrain inset. This is actual three-coordinate terrain geometry projected orthographically into SVG, with depth-sorted surface faces, observer, bearing trace and cardinal labels. The main map is untouched. Native sliders support arrow-key rotation/elevation; reset restores 35°/35° and 1×. Visual exaggeration never enters the shared section solver. No animation, GPU context, downloads or external assets are needed.

The independent synthetic grid extends the section fixture to 200 m east and adds an 11 m ridge at 100 m east. The original 11 m north ridge is retained. This is computed experimental evidence, not observed terrain, PVGIS coverage or actual clearance. The metric local datum is unrelated to the 50 m ellipsoid assumption. There are no source release or availability timestamps for invented static terrain; map valid time is displayed only as context.

## Integration for #284

Import `reliefGrid(gap?)`, `mesh(grid)`, `project(point,yaw,tilt,exaggeration)` and `sampleRay(grid,ray)` from `relief/model`. `Point` is `[east metres,north metres,elevation metres]`; projection returns SVG x/y and depth. Mesh omits any quad touching unknown terrain. `sampleRay` returns distance/elevation pairs and conservatively marks the entire suffix unknown after a missing cell, matching the shared solver; it caps display at 1,000 samples. Numeric evidence always comes from `solveSection` in `section/model`.

Use `sectionSelection` in `section/model` for instrument, bearing and distance updates. Relief subscribes to this same store, does not mutate map selection, and exposes bearing in its own panel. Camera and missing-strip switches are local presentation/experiment state. Closing the panel aborts DOM listeners and unsubscribes both ray and map observers. Reopening resets local camera/strip/graphics state and reads the current shared ray.

The text section is always present, including unknown flags. Disable graphics removes the mesh but preserves this fallback. Removed strips are at east/north 50 m, so both test ridge rays cross unknown cells. No mesh face or section segment bridges a gap. SVG uses orthographic projection rather than perspective foreshortening; no hidden-surface clipping beyond face sorting, photorealism, panorama or field validation is claimed. Unknown rays do not display an observer marker because the complete solver result is unavailable.

## Reproduce

From repository root:

```sh
npm ci --prefix poc/map/web
node --experimental-strip-types --test poc/map/web/src/extensions/relief/model.test.mjs
npm --prefix poc/map/web run build
(cd poc/map/web && npx playwright test -c src/extensions/relief/playwright.config.ts)
git diff --check
```

Actual: 2 model cases and 3 offline Chrome cases passed at 320/375/1280 px; production build passed with existing bundle-size advisory. At 1 m instrument height, north and east rays report 5.71° at 100 m; keyboard camera rotation and 3× scale change mesh coordinates without changing that angle. Missing strips reduce face counts and produce unknown sample suffixes; graphics-off preserves the readable text. Camera reset, width containment and remount with the section's changed instrument height (3 m → 4.57°) passed. Browser traffic is restricted to loopback, uses `?offline=1`, and stubs API responses unavailable. Main map independence follows from no basemap mutation calls; geographic registration was not separately measured. No screenshot visual audit was performed. No CSV or relative documentation links were added.
