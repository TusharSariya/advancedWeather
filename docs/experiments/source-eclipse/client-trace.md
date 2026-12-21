# Local native decode trace

Reviewed 2026-12-21. This is documented pseudocode for #70. It is unexecuted because native files and a verified DBF field map are unavailable.

[GeoPandas read_file](https://geopandas.org/en/stable/docs/reference/api/geopandas.read_file.html) returns a GeoDataFrame from a local file and accepts engine options. The [GDAL shapefile driver](https://gdal.org/en/stable/drivers/vector/shapefile.html) describes DBF attributes, companion projection files and encoding handling. Keep the complete archive and original attributes before any normalization.

```python
# Pseudocode. No provider calls, installation or guessed native column names.
frame = geopandas.read_file(local_umbra_shp)
if frame.crs is None:
    raise ValueError('unknown native CRS')
if not documented_field_map or not documented_clock_conversion:
    raise ValueError('unverified native metadata')
if any(name not in frame.columns for name in documented_field_map.values()):
    raise ValueError('required native field absent')
for _, row in frame.iterrows():
    raw_attributes = row.drop(labels=frame.geometry.name).to_dict()
    if row.geometry is None or row.geometry.is_empty or not row.geometry.is_valid:
        raise ValueError('unusable native geometry')
    # Preserve raw_attributes and frame.crs, asset identity and complete receipt.
    # Validate event ID against independent archive metadata.
    # Preserve the raw timestamp before evidenced conversion to UTC.
    # Keep contact_type=shadow-outline separate from any local limb contact.
    # Record unknown publication/release and revision order explicitly.
```

Missing file, corrupt ZIP, missing SHX/DBF, invalid encoding and decoder exceptions stop processing. Do not return an empty success or switch silently to imagery or centreline. A complete compatible retained archive may be selected under the same cutoff and event checks. The existing synthetic JSON reader tests sidecar structure only. It establishes no native decoder interoperability. An actual native test needs a licensed retained archive, documented field map and clock evidence before this pseudocode can run.
