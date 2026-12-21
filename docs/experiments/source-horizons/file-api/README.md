# File API

[Landing](../README.md) · [OpenAPI](openapi.json) · [examples](examples.json) · [native input](input.txt) · [recipe](recipes.py)

Checked 2026-12-21: [official file API](https://ssd-api.jpl.nasa.gov/doc/horizons_file.html). POST `/api/horizons_file.api` uses multipart/form-data, with required input file content and optional format (json default; this contract selects json). The HTTP client creates the multipart boundary; do not hand-set a boundaryless Content-Type. `input.txt` is ASCII text beginning !$$SOF; settings are NAME='value' lines. TABLE_TYPE selects OBSERVER. Input sidecar and observer-success response are matched to the same three hourly epochs, target, coordinates and AIRLESS settings. The JSON manifest's input string represents the content of a multipart file part, not a JSON request on the wire.

API signature version is 1.0. Result/error/signature response structure and errors follow the [query notes](../query-api/README.md); the same reduced synthetic success deliberately lacks real model metadata. There is no weather JSON array: result is a text report. Native units, UTC versus UT history, coordinate convention, cadence and unknown metadata are in [research](../research.md).

No maintained product SDK for this route was established after checking provider examples and Astroquery. The opt-in recipe follows JPL's Python requests example, with timeout, HTTP failure and basic payload guards; requests is only transport, not a Horizons decoder. The tested local reader is intentionally a reduced fixture parser. Comprehensive production parsing remains unverified. Prefer Astroquery query retrieval for ordinary small requests.

Anonymous access, no documented billing registration or paid tiers; no guaranteed latency, numeric reset period or retention/redistribution licence established. Same provider/backend as query route, serial calls and bounded backoff required; no pagination. Large input capability is not unlimited output. File submission must not bypass throttling. Transport failure stops unless an eligible archived calculation exists. Rights and cost formulas remain in research.
