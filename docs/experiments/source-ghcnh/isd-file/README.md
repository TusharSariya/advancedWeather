# Native ISD file slice

Checked 2026-12-21 UTC against the [NCEI format, 2018-01-12](https://www.ncei.noaa.gov/pub/data/noaa/isd-format-document.pdf). This is a local format contract, not an HTTP API. No verified stable file endpoint is executed or asserted here. Authentication, headers, HTTP status, quota and pagination are inapplicable to the local reader. Remote transport, retry and archive completeness remain untested; stop on a failed or incomplete download.

[examples.json](examples.json) holds synthetic ASCII records and expected local outputs/errors. [recipes.py](recipes.py) reads only the station/time and visibility slice; it preserves the entire record, including optional sections, without interpreting them. Other fields in examples are illustrative, not a complete meteorological validation fixture. No SDK input or response is implied. Python string slicing is the format reader; the original research explains why the rnoaa retrieval client was not selected.

Positions are one-based: 1–4 variable section length; record length is 105 plus this integer. Station 5–15 is text (retain leading zeros); date 16–23 YYYYMMDD and time 24–27 HHMM are UTC text. Visibility 79–84 is six ASCII digits in metres, 999999 missing and 160000 capped. Quality 85, variability 86 and variability quality 87 are mandatory raw characters. Missing quality is not a pass. Optional variable sections are opaque and retained. No gridded dimension, issue, publication or receipt field is created by the reader. Date validation, all other native elements, station lineage and final quality policy remain outside this slice.

The root proof checks success, missing, capped, suspect flag preservation, truncated and malformed samples. Root research covers access tiers, costs and rights; redistribution permission is unresolved for real payloads. These samples are synthetic and require no network, credentials or spend.

[JSON Schema](schema.json) describes the decoded native slice, not a NOAA JSON wire payload. Run `python -B docs/experiments/source-ghcnh/isd-file/validate.py` with the shared validation environment for positive and missing-field/type/range negative checks.
