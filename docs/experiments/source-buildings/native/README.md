# Native files and SDK inputs/outputs

Checked 2026-12-21. Core distribution is files, not a dedicated Buildings HTTP API. [Provider layout](https://docs.overturemaps.org/getting-data/cloud-sources/) uses `release/<yyyy-mm-dd.x>/theme=buildings/type=building/*.parquet` and a separate `type=building_part` partition. S3 base is `s3://overturemaps-us-west-2/`; Azure base is `https://overturemapswestus2.blob.core.windows.net/`. Resolve actual object names through the client/catalog; `*` is client glob notation, never a literal HTTP GET. No object was fetched and no binary response fixture is claimed.

[record.schema.json](record.schema.json) validates our decoded record subset; [examples.json](examples.json) is synthetic JSON, not Parquet bytes. Additional native columns are preserved. GeoParquet geometry is encoded in its declared geometry column (commonly WKB); inspect the file's geo metadata and CRS before conversion. Our local sidecar explicitly uses GeoJSON longitude/latitude positions in CRS84. This does not assert every future release's physical encoding. [query.sql](query.sql) preserves all columns; [recipes.py](recipes.py) prints the SDK recipe and reads the synthetic sidecar offline.

| Native field | Shape / interpretation |
|---|---|
| id, version | String feature identity, integer feature revision; not release date |
| theme, type | buildings; building or building_part |
| geometry | Polygon or MultiPolygon footprint; ring nesting, longitude first in decoded examples |
| bbox | Optional xmin/ymin/xmax/ymax numeric object; use overlap predicate |
| height | Optional/null numeric metres, positive; absent is unknown, not zero |
| num_floors | Optional/null positive integer count; no metre conversion |
| has_parts | Optional/null boolean for building; unresolved parts mean incomplete 3D evidence |
| building_id | Required parent identity on a part; fetch/join within same release |
| min_height, min_floor | Optional offset in metres or floor count; preserve separately |
| sources | Optional/null list of provenance objects; property-scoped source is distinct from whole-feature source |

Geometry alone cannot distinguish measured from inferred height. Carry external measurement evidence separately; keep every source entry. Schema deliberately allows other native properties (roof fields, names, materials, classes); it does not certify their types. The full upstream schema remains the authority: [building](https://docs.overturemaps.org/schema/reference/buildings/building/) and [part](https://docs.overturemaps.org/schema/reference/buildings/building_part/).

Request example: `record_batch_reader('building', bbox=(-52.72,47.55,-52.70,47.57))`. SDK output is a `pyarrow.RecordBatchReader` or None, then typed batches; no JSON wire response or HTTP pagination token exists at this layer. Repeat for `building_part`. Batch/file boundaries are chunking, not complete coverage evidence. `reader.read_all()` can consume substantial memory; process batches for real use. Empty/None must remain distinguishable from retrieval failure. The checked [API guide](https://github.com/OvertureMaps/overturemaps-py/blob/main/docs/python-api.md) documents index backoff for 429/5xx and `StacIndexWarning` before full scan. Convert that warning to failure. Preserve exception details locally, record incomplete receipt, and never silently retry as a global scan. Parameters for selecting a pinned release were not verified; use explicit archived paths in SQL instead. SDK execution is untested and opt-in only, disabled by default in this research package.
