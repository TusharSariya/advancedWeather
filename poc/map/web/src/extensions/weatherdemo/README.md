# Weather comparison

Simulated v2 inputs, not observations or forecast accuracy evidence. The production
extension compares independently selected scenarios on the application clock,
nearest site cell and field units. Both readings remain side by side; the labelled
Map scenario selector switches the shared geographic raster without changing the
viewport. Total cloud, cloud decks, fog, visibility and wind components are available.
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
on port 49274. Actual result: three tests passed, at 320, 375 and 1280 CSS pixels.
At frame 6 the tests observed St. John's A 80%, B 30%, difference 50 percentage
points and Whitbourne A 20%. They selected low cloud and wind east, exercised the
map selector by keyboard, and verified no document horizontal overflow. After
two seeks and injected B HTTP 503, A remained readable and the difference was
unavailable. Build/typecheck passed. No new dependencies or provider requests.

## Remaining acceptance gaps

This implementation provides side-by-side numerical readings with one switchable
map, not two simultaneous geographic views. Automated evidence does not yet cover
delayed B delivery, profiles/blend before and after zoom, both wind components at
both sites, scenario changes, or the full combined #257 walkthrough. These are
outstanding acceptance work; this module must not be treated as completion of
#274 or its parent. Screenshots were not recorded.
