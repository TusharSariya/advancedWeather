# Local Avalon grid crop (#369)

Evidence date: 2026-12-22. Implementation: [grid module](../../../../poc/map/server/m3/grid/__init__.py). This experiment makes zero external requests, downloads zero bytes and spends $0. Generated fixtures stay in memory. No forecast skill is measured.

`Grid(decoded)` accepts the arrays from `m3.decode.decode_file`. It checks the #22 dimensions, rotation and scan flags. `inverse(index)` returns original index, row, column and geographic centre. `crop()` returns a JSON array of `{index,lat,lon,corners,value}`; corners contain four ordered `[longitude,latitude]` pairs. Longitudes are normalized to [-180,180). Masked values remain null. Both public town anchors fit within 47.22–47.76 N, 53.85–52.41 W: approximately 22 km north/south and 23 km east/west margins. This is a deliberately bounded demonstration, not island-wide coverage.

Footprints average the four neighbouring decoded centres at each vertex. Shared vertices agree. These are geographic interpolation approximations, not exact rotated-grid boundary transforms. The outermost row and column are omitted rather than extrapolated. Crop membership uses centres; polygons can extend half a cell beyond the crop. `lookup(lat,lon)` returns the nearest cropped centre, original row/column, value and spherical distance in km only when the query is inside that cell footprint and crop bounds. Outside remains unfilled. On severely distorted grids this conservative rule can reject a query; this implementation targets the specified small Avalon region.

The optional `expected_fingerprint` binds ordered geographic coordinates as well as metadata. Capture and retain a trusted `grid.fingerprint` when approving a grid; subsequent grids must use it to detect coordinate-array reversal or swapped axes that preserve otherwise plausible metadata. Metadata alone cannot detect silently reordered values. A new fingerprint is not automatically trusted.

## Reproduce

Use the locally cached environment described in the [decoder report](../decode/README.md), Python 3.13.12, Python eccodes 2.51.0, ecCodes C API 2.50.2, and its pinned numpy dependency:

```sh
PYTHONPATH=poc/map/server /tmp/m3-368-env/bin/python -B -m unittest discover -s poc/map/server/m3/grid -v
```

Expected and actual: four tests pass. The asymmetric synthetic 5×5 field recovers index 6/value 11, preserves a missing centre, shares polygon vertices, excludes external queries and excludes native edges. Reversed flags, changed dimensions and fingerprint mismatches fail. An independently generated ecCodes rotated-grid sample compares interior indices/values with `codes_grib_find_nearest`, and confirms its edge index while our explicit edge policy leaves that cell unfilled.

The retained [#22 point evidence](../../22-hrdps-fields/extract.json) supplies indices 2552475 and 2494042. Tests recover their native row/column arithmetic and independently reproduce their distances within one metre (rounded geographic coordinates and earth-radius conventions differ). This does **not** reproduce a full-grid nearest search: the original binary and full geometry were not retained. Exact recovery on the matching historical grid remains unverified. Synthetic matching pole metadata cannot reconstruct missing first-point/increment evidence honestly. #370 can compare a newly captured matching grid against independent ecCodes town lookups; that is new evidence, not a replay of the missing binary.

No time fields are altered: decoded issue, complete receipt and valid time remain separate on the parent decoded object. The crop is solely a spatial view and cannot establish historical eligibility or percentage observing success. No raw provider file is committed.
