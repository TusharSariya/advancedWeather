# Field consumers

Import `FieldsClient`, `Field`, `Scenario`, `Level`, `frameForUTC`, `cellForCoordinate` and `sampleRaster` from `./client` (adjust the relative import from your extension). This supporting library adds no panel and performs no eager fetches.

```ts
const client = new FieldsClient();
const frame = frameForUTC(selection.validUTC!); // throws for missing/off-clock time
const raster = await client.raster('A', frame, 'cloud_total', 0, signal);
const value = sampleRaster(raster, 234, 198); // 80 at frame 6; null for unknown
const series = await client.series('A', 234, 198, 0, signal);
const profile = await client.profile('A', frame, 234, 198, signal);
```

Use the actual selection's UTC time; do not create a second clock. Map supported scenario IDs to A/B explicitly; reject unsupported scenarios. All supplied coordinates are illustrative; unsupported pins must not inherit a named site's values. `cellForCoordinate` returns null outside coverage. `point`, `series` and `profile` avoid raster downloads. `raster` validates metadata, exact grid, byte count, hash, finite ranges and independent validity before returning typed arrays. Never infer cloud total from overlapping levels. All results are simulated; valid times do not prove historical availability.

Pass the feature's abort signal, discard results after selection changes, and limit active raster loads to two at once. Keep unavailable data distinct from rendering errors. Server cache is bounded, client library has no retained cache. Render inactive features only when opened; this module has no registration side effects. Run `node --test poc/map/web/src/extensions/fields/client.test.mjs` from root (Node 26); `npm run build --prefix poc/map/web` checks all TypeScript. Both pass. Browser UI and animation performance are downstream checks.
