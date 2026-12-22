# Weather comparison

Simulated v2 inputs, not observations or forecast accuracy evidence. The production
extension compares independently selected scenarios on the application clock,
nearest site cell and field units. Both readings remain side by side. At 900 CSS pixels and wider, the shared map
shows the left scenario on its left half and the right scenario on its right half.
On narrow screens, the labelled Map scenario selector switches the geographic
raster without changing the viewport. Total cloud, cloud decks, fog, visibility and wind components are available.
Time/altitude, wind movement and blend buttons open the existing integrated panels.

The shared BlendCache bounds completed raster retention to 24 slices. Changing time,
field or site clears differences immediately. Each side resolves independently;
generation checks discard superseded responses. Closing the panel aborts requests,
clears the cache and disposes the raster. M1 replay is excluded.

## Downstream interface

Exported ComparisonSelection describes version 1, scenarios [left, right], field,
validUTC and site. Listen on the application element for weathercomparison
CustomEvents. The current JSON is also on .weatherdemo.dataset.selection.
Events are selection intent, not proof that both rasters loaded. Unknown readings
must remain unknown. Release and actual availability are unknown.

## Reproduction and measured results

From repository root:

```sh
npm ci --prefix poc/map/web
python3 -B poc/map/scene/generate.py poc/map/scene/output
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
npm run build --prefix poc/map/web
cd poc/map/web
npx playwright test --config src/extensions/weatherdemo/playwright.config.ts
```

Production browser/API tests block all external traffic and run the loopback server
on port 49274. Actual result: four tests passed, at 320, 375 and 1280 CSS pixels.
At frame 6 the tests observed St. John's A 80%, B 30%, difference 50 percentage
points and Whitbourne A 20%. They selected low cloud and wind east, exercised the
map selector by keyboard, and verified no document horizontal overflow. After
two seeks and injected B HTTP 503, A remained readable and the difference was
unavailable. Build/typecheck passed. No new dependencies or provider requests.

## Combined #257 walkthrough

The fourth browser test runs the real production application/API offline. Start
at frame 6, St. John's and total cloud: A 80%, B 30%, difference 50 percentage
points. Inspect low cloud, fog and both wind components at St. John's and
Whitbourne. Zoom, exchange left and right scenario identities and return to
total cloud. Open Time and altitude, verify the profile ready state before and
after zoom. Open Wind movement and inspect m/s before and after zoom. Open
Weather blend: Whitbourne cloud remains 20% before and after zoom. Return to the
comparison, delay B at frame 7, seek to frame 8 and fail that B slice. A stays
readable; differences remain unavailable. Enter trip mode and return to the
comparison to verify that M1 cannot expose these simulated values.

Actual result: all four tests passed after these additions. The test server
builds and typechecks the production application before running. The suite also
checks the desktop divider and keyboard narrow-screen selector.

## Limits

The geographic split uses the existing flat north-up map and nearest-cell
masking; its seam is quantized to raster columns. Each column is projected once
per redraw, and movement/resize redraws the shared renderer. This is a split
viewport, not duplicated independent cameras. No additional basemap requests.
Changing camera rotation/pitch would require extending the mask projection.
The profile/wind/blend walkthrough checks successful UI states and stable
numeric readings across zoom; it does not establish scientific forecast skill.
No screenshots or field observations are claimed.
