# Datamart file download

[Landing](../README.md). Checked 2026-12-21: [official layout](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_hrdps/readme_hrdps-datamart_en.md), [distribution](https://eccc-msc.github.io/open-data/msc-datamart/readme_en/), [usage policy](https://eccc-msc.github.io/open-data/usage-policy/readme_en/). [Spec](openapi.json), [manifest](examples.json), [recipe](recipes.py).

GET uses a date, UTC cycle, three-digit lead and provider filename, not latitude query parameters. There is no request body, auth header, pagination or numeric JSON response. `Accept: application/octet-stream` is a client preference; exact server MIME and error body are unverified. The spec uses wildcard binary success and deliberately unspecified default error content. No synthetic JSON weather response is presented as wire GRIB. `examples.json` binds a placeholder string to GET/200; it is documentation notation only. Native binary framing is tested separately.

Illustrative request (not executed and not a claim that this file exists):
`GET https://dd.weather.gc.ca/20270109/WXO-DD/model_hrdps/continental/2.5km/18/008/20270109T18Z_MSC_HRDPS-WEonG_VISIFG_Sfc_RLatLon0.0225_PT008H.grib2`
Matched synthetic result: HTTP 200, body GRIB2 binary, reference 18:00 UTC plus eight hours targets 02:00 UTC. Error example: HTTP 404, body unspecified, no record admitted. 429/timeout/partial response also stop; no automatic retries. Seven-day local retention and 30-day provider retention differ. Systematic use requires Sarracenia AMQPS notifications, not this ad hoc GET recipe; see the SDK and cost matrix in [research](../research.md).

Only file download is specified here. AMQPS is not HTTP and has no fabricated OpenAPI path; message schema and broker configuration are not verified in this work. HPFX is documented as alternative distribution, but exact current path and byte equivalence remain unverified. Do not silently rewrite the host. Anonymous public access has no documented paid tier or account requirement; limits, attribution and local costs still apply.

The opt-in recipe reads an already-downloaded local GRIB using ECMWF cfgrib/xarray, rather than handwritten meteorological decoding. It makes no downloads. Native output is an xarray Dataset with coordinates, dimensions, attributes and decoded arrays, not the wire body. Full file length/terminator checks precede the reader; table interpretation, actual level, missing bitmap and rotated coordinates require real validation. No reader installation or HRDPS payload test occurred.
