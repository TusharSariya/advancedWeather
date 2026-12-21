# Documented file interface

Checked 2026-12-21 UTC against the [official documentation source](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_raqdps-fw/readme_raqdps-fw-datamart_en.md) after the rendered page failed. GET path tokens, surface Sfc, column EAtm, rotated RLatLon0.09 and the example filename are documented. The example is historical and outside the rolling retention window, so a current success is not implied.

[OpenAPI](openapi.json) describes the single file operation. [Request](request.json) binds the documented filename to cycle 00 and lead 003. All path fields are required. No request body, query, special header or API key is documented. There is no file pagination. Each requested variable/lead needs its own object. Lead must be 000–072, with the stricter numerical bound tested locally.

[Examples](examples.json) binds synthetic success and error bodies to method, direction and status. The binary success string is an explanatory marker, not a GRIB file or decodable payload. MIME and error content/status are unverified and explicitly illustrative. No response headers are guaranteed. Retry budget and throttling limits remain unknown. Stop on an error or truncated message, and record successful receipt only after complete decoding.

Native GRIB edition 2 contains message metadata and arrays. Preserve identification tables, process, grid, parameter, level, forecast time, statistical interval and missing masks. [Native sidecar schema](native-schema.json) validates the [synthetic metadata example](native-example.json). This sidecar describes interpreted fields and is not a JSON response from Datamart. Units and averaging remain unknown for this column difference example. SDK output is an xarray Dataset with decoded coordinates and attributes, whose exact CMC mapping requires a real-file test.

[Recipes](recipes.py) offers a tested local sidecar reader and an explicit opt-in cfgrib reader. No network calls occur. [cfgrib](https://github.com/ecmwf/cfgrib) documents xarray.open_dataset and Apache-2.0 licensing, with active history checked today. ecCodes and CMC local table support remain adoption checks. Sarracenia is the preferred ongoing acquisition candidate. AMQP is a distinct messaging protocol, with no invented HTTP operation here. Its message shape, broker settings and permissions require separate verification before use. Display pages likewise have no verified numeric API contract in this research.

The landing report contains tiers, dry cost formulas, retention and unresolved rights. Neither client availability nor public URLs establish redistribution rights.

Run the root proof and, with the shared validation tools available from master, run:
```sh
python -B scripts/source_contracts/validate.py docs/experiments/source-firework/datamart
```
Binary and parameter semantics need the local checks in addition to the shared body validation.
