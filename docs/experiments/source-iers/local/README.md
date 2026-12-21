# Local sidecar

Bundled tables are local distribution files with no invented HTTP API. [Schema](record.schema.json), [sample](example.json) and [reader](recipes.py) describe a synthetic subset of native fields after SDK parsing. JSON is a local sidecar, not the provider wire format. MJD is UTC days, UT1−UTC is seconds. Missing values retain null. The sample epoch is invented and unrelated to the Jupiter fixture. Full native parsing is delegated to Astropy and remains untested.

The root proof validates this reader, malformed records and replay policy. JSON Schema Draft 2020-12 validates the sample structure. Leap expiry remains tested in the original fixture. Polar motion is discussed in the report but is outside this small sidecar.
