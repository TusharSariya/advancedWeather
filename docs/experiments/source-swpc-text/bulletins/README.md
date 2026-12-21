# Text download operations

Checked 2026-12-21 against [three-day documentation](https://www.swpc.noaa.gov/products/3-day-forecast) and [27-day documentation](https://www.swpc.noaa.gov/products/27-day-outlook-107-cm-radio-flux-and-geomagnetic-indices). The former links its download and specifies 0030/1230 UTC issuance. The latter specifies Monday issuance by 1500 UTC. Delivery latency remains unknown.

[OpenAPI](openapi.json) describes the two stable GET file paths on services.swpc.noaa.gov. No parameters, body, authentication or required request headers are documented. Suggested Accept is text/plain. Wire response is text, with metadata headers and tabular/narrative sections. The exact returned media type, status-specific errors, cache headers and optional fields need live verification. The default error body is a synthetic opaque failure, not a promised provider format. A 200 response alone cannot establish usable content.

[Examples](examples.json) are invented abbreviated native-style bulletins, bound to method, operation, status and content type. They preserve product identity, issue text, date columns and values. They do not assert a complete native grammar. Three-day Kp has dated three-hour UT bins and dimensionless values. The longer outlook contains daily radio flux, A and maximum K. Radio flux units, null markers and header variants remain unverified. There is no grid, local site or ensemble axis. Issue times differ from receipt and validity. Do not assume sequential revision IDs from text.

Concrete requests are GET /text/3-day-forecast.txt and GET /text/27-day-outlook.txt with no query. Each has matched named success and generic error examples. These are latest-file routes without pagination. Retain complete bodies and first receipt for replay. Archive discovery remains a portal/manual route until exact edition filenames and product equivalence are verified. No invented archive API is supplied.

The landing report records client assessment. No suitable verified typed SDK covers both files. The community MCP get_forecast wrapper combines texts and needs individual provenance testing. [Recipes](recipes.py) therefore use a local reader by default and expose generic retrieval only behind allow_network=True. This returns body/status/headers without pretending to parse the provider table. It requires a separate receipt logger and validated native parser. Header checking is deliberately limited and does not certify semantic validity.

Anonymous access is documented by public links. Quotas, response ceilings, SLA, paid tiers and retries remain unverified. The one-megabyte cap is a local recipe choice. On failure or throttling stop or use an eligible retained edition, without retry loops. No execution or credentials are needed for examples. The 27-day page permits reuse of the Weekly, but equivalence of every separately delivered bulletin and its reuse terms still requires confirmation. Costs follow the landing report's two-file workload.

Validate offline from a checkout containing the merged shared tools using:
`python -B scripts/source_contracts/validate.py docs/experiments/source-swpc-text/bulletins`.
This checks body examples and OpenAPI structure, not native text grammar or scientific meaning.
