# WorldCover source inspection

Refs #545, parent #455. Verified 22 December 2026.

Open Source catalogue, Inspect local catalogue, ESA WorldCover, then Open source view. The view opens the retained 2021 v200 classes through the existing terrain renderer and read-only API. St. John’s centre is Built-up and Whitbourne centre is Grassland. The crop outline, native pixel bounds, categorical colours, availability masks, receipt, expiry and attribution remain visible. A bearing samples 21 native cells through one kilometre. Zoom opens the retained crop.

The map shows the inspected native pixels. Unpainted cells remain outside the inspection overlay. A class does not establish height, obstruction or access. The annual edition stays independent of the selected weather hour. Missing and masked evidence remains unknown. Source cleanup aborts pending reads and removes its map layers.

The production build and eight repository tests pass. The source browser check passes at 320 and 1280 pixels for catalogue entry, both actual town classes, bearing keyboard wrap, native footprint zoom, missing response and recovery, delayed response rejection, unchanged forecast hour and cleanup. External requests are blocked and zero are attempted. The shared renderer and underlying #632 checks cover native land/water transitions and mask decoding.

Run the loopback server with the permitted local cache, then run the following from the repository root.

```sh
BASE_URL=http://127.0.0.1:49545 node poc/map/e2e/m4/ui/source-48/check.mjs
npm run build --prefix poc/map/web
python3 -B -m unittest discover -s tests
git diff --check
```

No provider requests, cache writes, raw data publication or spending occurred. #474 and #475 retain combined navigation and release verification.
