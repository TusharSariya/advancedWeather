# Retained Jupiter track

This read-only extension loads the committed [issue 18 evidence](../../../../../docs/experiments/18-jupiter-track/README.md).
`parse_track(site, document)` validates site coordinates and astronomy configuration,
rejects duplicate instants and invalid angles. `lookup(site, valid, target)` returns
an exact sample or an explicit unavailable result. Sites are `st-johns` and
`whitbourne`, at the illustrative coordinates with assumed 50 m ellipsoid height.
The endpoint is automatically registered by the existing extension loader.

From repository root:

```sh
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
poc/map/server/.venv/bin/python -m unittest poc.map.server.extensions.track.test_track
python3 -B docs/experiments/18-jupiter-track/proof.py
npm ci --prefix poc/map/web
npm --prefix poc/map/web run build
git diff --check
```

Expected and observed: three unittest cases pass, covering all 16 frozen angles
within 0.050000001 degrees, 22 records, reversed longitude, site mismatch,
duplicate time, unsupported target/site, absent intermediate time and equivalent
local-offset UTC lookup. Build passes with the existing large bundle warning.
St. John's 01:30Z angles round to 95.8 and 24.1 degrees. These are computed NASA/JPL
Horizons API 1.2 records, not field observations, forecast skill or simulated
examples. The source model is jup365_merged, sampling cadence 1800 seconds.
No interpolation, terrain/refraction correction, independent ephemeris validation,
new provider request or as-issued availability inference is performed. Missing
source files remain request failures, distinct from a valid absent sample.
Frontend type checking is covered by the build; browser layout is not applicable
to this supporting library and no browser rendering claim is made.
