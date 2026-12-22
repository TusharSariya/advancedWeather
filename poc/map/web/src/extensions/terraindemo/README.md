# Integrated terrain comparison (#284 / #259)

Open Terrain → Terrain comparison demo. Select either illustrative town. The existing map clock starts at frame 6, 2027-01-10 01:30Z (January 9 at 22:00 America/St_Johns). The embedded #276 dome, coarse circular horizon, bracket table and independent synthetic section share this selection. The white dashed circular arc uses retained exact target samples and breaks across missing records. Gold marks the current target. The synthetic mesh uses #282 projection and grid; its gold section and numeric samples use #281's solver with the same eastward Jupiter bearing. White dashed mesh ray denotes the target direction. Building, vegetation and glare use #283's independent evaluators.

Coarse PVGIS geometry and synthetic metric ridge are separate labelled modes displayed together for comparison. Instrument height affects only the synthetic calculation. Hiding the east sector removes the 90° coarse sample and synthetic 50 m strips. Neither missing evidence nor disabled obstacle layers certifies clearance. Actual clearance always remains unknown; coarse height compatibility remains unverified. The 50 m ellipsoid assumption is not interchangeable with the terrain reference. No release or actual availability is inferred from valid UTC.

## Consumer interface for #287

Import `terrainEvidence` from `terraindemo/model.ts` (also exported by index). Arguments are site, valid UTC, synthetic instrument height (default 1 m), missing-sector experiment (default false), enabled sector IDs, and target (default Jupiter; null means the labelled Jupiter reference). Result includes profile, bracket pair, interpolated terrain, margin, ray, grid, section, synthetic margin, independent layer evaluations and explicit unknown clearance/unverified compatibility. Unknown sites, unsupported targets and absent exact times yield no numeric margin. This is a synchronous retained-fixture adapter, not proof of provider availability. Consumers with a failed/missing current target response must pass null UTC; the real demo does so and clears previous geometry before each request. Subscribe to the existing extension context, retain its cutoff and dispose subscriptions; never create another clock.

## Reproduce from repository root

```sh
npm ci --prefix poc/map/web
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
python3 -B poc/map/scene/generate.py poc/map/scene/output
npm run build --prefix poc/map/web
poc/map/web/node_modules/.bin/playwright test -c poc/map/web/src/extensions/terraindemo/production.config.mjs
git diff --check
```

Tests start a fresh production API on loopback 49284, serve the production build, use offline mode and block external browser traffic. The adapter test bundles the model in memory with the already installed Vite bundler; no extra dependencies or generated tracked files.

Actual results: build passed with existing bundle-size advisory; all four tests passed. All 22 retained #21 margins agree to eight decimal places and both bracket bearings match. At 22:00, both sites display their eastward bearings (95.842° and 95.137°); keyboard height arrows raise 1 to 3 m, changing the synthetic highest angle from 5.710593° to 4.573921° while coarse margins are identical. Real panel checks pass at 320/375/1280 CSS pixels without horizontal overflow. Keyboard Space hides the sector, making coarse margin and synthetic section unknown. Independent glare can be disabled. Unsupported sites/targets, absent time and 15-minute track gaps suppress margins. A withheld production sample removes current markers and splits the circular trajectory into two subpaths. Previous geometry is cleared while new data loads.

An initial test selector included select-option text in its accessible name and timed out; the site control now has an explicit accessible label. These are reproducible computed fixtures, not field observations, visibility probabilities or forecast skill. No panorama, real height compatibility, between-cell peak detection, curvature/refraction, screen-reader audit or screenshot visual review is claimed. The projection is orthographic. No CSV changes or relative documentation links were introduced. No external provider requests or charges.
