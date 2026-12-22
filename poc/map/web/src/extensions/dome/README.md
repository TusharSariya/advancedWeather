# Sky dome

Registered Sky panel `dome` uses the shared selection clock and #275 local adapter.
Choose a supported town in the map, open Sky dome, and move the map time control.
Two current marks compare St John's (small circle) and Whitbourne (large circle);
table buttons select the trajectory site with native keyboard activation.
North is up, east right, altitude radius linear from horizon to zenith.
Below-horizon angles remain in the table, without a sky marker. Missing samples
break paths. A 15-minute intermediate frame has no current computed marker.
The trajectory reference window is 00:00–04:30Z on January 10, 2027.

Exports `project`, `trajectory`, `DomeRecord`, `registerDomeOverlay` (from geometry)
and `setDomeTargetAdapter`. A target module can install its compatible adapter
factory, returning status/reason/record; simulated records must carry evidence
`simulated` and provenance. The factory disposer restores the computed adapter.
Overlays receive an SVG group and selected ray (or null), and return cleanup.
Register before opening the panel; overlays refresh on selection changes.
Terrain/annotation overlays must not reinterpret AIRLESS altitude as clearance.
No sample site is substituted for an unsupported pin. All requests are aborted on
close or replacement; no work runs while the panel is inactive.

From repository root:

```sh
npm ci --prefix poc/map/web
node --experimental-strip-types --test poc/map/web/src/extensions/dome/geometry.test.mjs
npx --prefix poc/map/web playwright test -c poc/map/web/src/extensions/dome/browser.config.mjs
npm --prefix poc/map/web run build
git diff --check
```

Results: two analytic tests passed (north, east, zenith, 359°–1° seam,
below horizon, invalid angles, missing/cadence gaps). Three Chrome UI tests passed
at 320/375/1280 CSS px using the real registered panel and retained #18 response
rows through a local route double. At 01:30Z both marker coordinates agree with
the corresponding angle-table rows within 0.01 SVG units. Keyboard town selection,
no horizontal panel overflow, 01:15Z missing marks and unsupported-site empty
trajectory passed. Build passed with the existing large-bundle warning.

Limits: browser selection is injected through the real extension context because
the weather API is absent in this isolated test; this does not verify core frame
loading. External network calls are blocked. Analytic points are synthetic tests,
retained angles are computed evidence, and neither is a field observation.
Release/availability remain unknown. No forecast skill or terrain clearance is
claimed. No CSV changed and this document has no relative links.
