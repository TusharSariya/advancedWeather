# April 2024 shadow download

[SVS documentation](https://svs.gsfc.nasa.gov/5123/), checked 2026-12-21, links the exact ZIP path in [OpenAPI](openapi.json). GET https://svs.gsfc.nasa.gov/vis/a000000/a005100/a005123/2024eclipse_shapefiles.zip has no documented query, body or authentication. The response is archive bytes. MIME, redirects, cache headers, length and errors remain unmeasured. No pagination applies.

Documented layers include center.shp, duration.shp, ppath.shp, ppath01.shp, umbra_hi.shp, umbra_lo.shp, upath_hi.shp and upath_lo.shp. High-resolution umbra samples occur every second with regional coverage. Low-resolution samples occur every ten seconds globally. Preserve SHX, DBF and projection companions. Exact fields, types, null codes, CRS and timestamp encoding remain unverified.

[Examples](examples.json) is empty because the payload is binary. [Fixture](../fixture.json) and [schema](../record.schema.json) describe a synthetic decoded sidecar with invented field names. [Recipe](recipes.py) checks polygon closure locally. Corrupt archives, missing layers, unknown CRS or clock and unavailable responses must stop extraction. No provider error body is invented. Bounded retry behavior requires an operational adapter.
