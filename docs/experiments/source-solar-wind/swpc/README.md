# SWPC RTSW native service

Checked 2026-12-21. This folder describes the two selected GET operations at services.swpc.noaa.gov. [OpenAPI](openapi.json) and [bound examples](examples.json) cover magnetic Bz and proton speed. Every example is synthetic.

| Request | Success representation |
|---|---|
| GET /json/rtsw/rtsw_mag_1m.json, Accept application/json | Array of objects with time_tag, source, active and bz_gsm |
| GET /json/rtsw/rtsw_wind_1m.json, Accept application/json | Array of objects with time_tag, source, active and proton_speed |

No request body, query, authentication header or pagination is established for these public file routes. HTTP status and raw bytes must be retained. The default text error is an illustrative transport envelope, not a documented NOAA error schema. Treat malformed JSON, empty data, timeout, throttling and non-success as unavailable. Do not retry automatically without a budget. Limits, quotas and Retry-After behavior are unknown.

The [provider product](https://www.swpc.noaa.gov/products/real-time-solar-wind) establishes the measurement purpose. The [client parser source](https://raw.githubusercontent.com/Tabrigos/swpc-kit/main/src/swpc_kit/parse/solar_wind.py) provides the field and endpoint evidence. This is a selected local acceptance schema, not a provider-issued complete contract. Source code requires identity and time, handles nullable numeric values and sorts samples. Required fields in OpenAPI are our minimum input requirement. Extra native fields remain allowed and retained by the local reader.

Bz uses nT in GSM and speed km/s. Both feeds have spacecraft and active flags. Exact time_tag spelling/offset forms and optional quality semantics need provider validation. Require an explicit UTC interpretation before joining. No local Earth grid is applicable. Preserve source, frame and original precision. A missing measurement remains null. Never use a GSE component as GSM or combine a fresh magnetic record with stale plasma.

[recipes.py](recipes.py) reads the synthetic native objects offline. Its explicit parse_with_sdk function invokes the documented pure swpc-kit parsers only on supplied bytes. SDK output consists of typed models rather than the wire array. The SDK can filter implausible values and sort samples, so retain skipped records and original bytes separately. The minimal examples do not claim to satisfy the SDK's full required-field set. SDK execution is unverified.

For future retrieval, the client documents rtsw_mag_1m and rtsw_wind_1m methods. Caller construction and raw response preservation need integration verification before execution. There is no network recipe here until those details are validated. Local parsing needs no credentials. See the parent report for library licence, maintenance and dry costs.

Legacy table-array windows remain unverified following the inaccessible 2026 format notice. No OpenAPI operation is invented for them. The provider display is a human view, and the local fixture is a file. Neither is a separate HTTP API.

Run python3 -B docs/experiments/source-solar-wind/proof.py. On a checkout containing the merged shared tools, validate with python -B scripts/source_contracts/validate.py docs/experiments/source-solar-wind/swpc in the documented validation environment. The older task branch can use an isolated copy of those tools from master. Validation checks example bodies and structure, not remote behavior.
