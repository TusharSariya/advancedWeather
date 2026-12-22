# Retained replay API

`GET /api/extensions/v1/replay?scene=jupiter-trip-m1&version=1` returns a versioned
read-only envelope. `retained` is the complete frozen M1 expected.json, read from
the repository rather than copied. Other fields identify the target, site aliases,
continuous 10-minute goal, travel/setup/pack-up assumptions and provenance.
Unsupported scene/version, missing file or absent trace returns 422 without
exposing filesystem paths. No exploratory map inputs are accepted.

```sh
uv venv --python 3.14 poc/map/server/.venv
uv pip install --python poc/map/server/.venv/bin/python -r poc/map/server/requirements.lock
PYTHONPATH=poc/map/server poc/map/server/.venv/bin/python -m unittest discover -s poc/map/server/extensions/replay -v
```

Actual: two tests pass. Full retained equality and 20/20/5 minute outcomes with a
10-minute continuous goal pass. Wrong scene, unsupported version, missing path
and empty trace reject. No CSV files or M1 sources changed. These tests exercise
the loader, not HTTP transport. All results are synthetic computed evidence.
