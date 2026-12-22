# Local TCDC decoder (#368)

Evidence date: 2026-12-22. No provider requests, downloaded bytes or spend in this experiment. Synthetic files exist only in temporary directories during tests and are deleted afterward. Historical evidence remains in the [#22 extract](../../22-hrdps-fields/extract.json); its original audit date is preserved. No forecast skill or current source coverage is measured.

The implementation validates the retained numeric TCDC mapping (discipline/category/number 0/6/1, master/local tables 4/1, centre cwao, surface, instantaneous template 0). This intentionally rejects unreviewed table versions. Names and units returned as `unknown` by ecCodes do not override the [retained provider mapping](../../22-hrdps-fields/README.md). All present values must be finite percentages in [0,100]. Bitmap zero means unavailable (`None`), including when its decoder sentinel lies outside that range; valid zero stays zero.

## Rerun from repository root

Python 3.13.12, Python eccodes 2.51.0, ecCodes C API 2.50.2 were tested. The dependency file pins all eight installed packages. An isolated environment was built using the existing local uv cache, with no downloads:

```sh
uv venv /tmp/m3-368-env
uv pip install --offline --python /tmp/m3-368-env/bin/python -r poc/map/server/m3/decode/requirements.txt
PYTHONPATH=poc/map/server /tmp/m3-368-env/bin/python -B -m unittest discover -s poc/map/server/m3/decode -v
```

A clean checkout needs these packages pre-provisioned in its local cache; an empty cache fails installation offline. No network fallback is part of this procedure.

Expected and actual: all three focused tests pass. The retained two town metadata examples are both 100%, valid 2026-12-21 01:00Z (2026-12-20 21:30 America/St_Johns). A synthetic 60-minute lead equals the retained one-hour lead. Wrong day, parameter, table, level and interval are rejected. A generated 2x2 rotated GRIB2 passes through the real file decoder and yields `[0,100,None,42]`; HTML is rejected. Values 101%, negative and NaN are rejected. The retained TCDC receipt at 18:19:38.696023Z is after its 01:00Z validity, so it cannot inform that earlier forecast decision. Release, complete receipt and validity remain separate.

## Downstream handoff

`m3.decode.decode_file(path, *, expected_issue, expected_valid, received_utc)` consumes exactly one complete local GRIB2 message. Callers provide aware UTC datetimes for expected run, expected validity and complete receipt. The output dictionary contains `metadata`, `values`, `latitudes`, `longitudes`, `issue_utc`, `valid_utc`, and `received_utc`. Values and geographic coordinates share ecCodes scan order; missing cells are `None`. Metadata includes grid dimensions, rotation and scanning flags for #370. The decoder does not select towns, crop grids or authorize receipt eligibility; downstream historical selection must compare complete receipt with its decision cutoff.

Limitations: the real #22 binary was not retained, so this reproduces its metadata and cells, not a new decode of that source file. Real HRDPS bitmap behavior, operational file variants and full-grid spatial correctness remain unverified. The generated bitmap fixture proves software handling only. No percentage denotes observing success. No provider or shared contract change is included.
