# WeatherNext through Cloud Storage

[Back to landing page](../README.md). [OpenAPI](openapi.json), [four-layout metadata examples](examples.json), [Python recipes](recipes.py), [native format notes](formats.md), [decoded illustrative arrays](decoded-example.json).

Two real HTTP operations, objects.list and objects.get, serve metadata, whole media and byte ranges. Geographic selection is performed by the Zarr client, not an invented storage query parameter. Four data layouts share this API: canonical ensemble, canonical statistics, spatial ensemble and spatial statistics. Their exact buckets/prefixes, axes and differences are listed together in [formats.md](formats.md).

`canonical(project, statistics=False)` follows the documented obstore/Zarr/xarray path, checks is_processed and non-NaT horizon, selects sample 7 and three leads at two sites and rejects missing cells. `statistics=True` selects the corresponding mean without a member axis. `object_bytes` reads metadata and generation-pinned media with a per-object cap. These functions make service requests only when explicitly invoked; their imports/default execution do not. Metadata itself can incur charges. Whole-store transfer additionally needs an aggregate object/byte manifest and cap, not just a per-object limit.

Object names must be percent-encoded as one path segment. Requester Pays uses the caller billing project. Range offsets come from native shard metadata, not geographic coordinates. HTTP media bytes are not JSON weather records; xarray decodes them to a Dataset. Coordinate names, codecs, dtypes and exact selected cells must be read from the real store. The [decoded fixture](decoded-example.json) is an illustration, not on-wire JSON or measured native data. Live mutability and partial reads require consistency checks.

Validation: `python -B scripts/source_contracts/validate.py docs/experiments/source-wn3/cloud-storage` after [shared setup](../../../../scripts/source_contracts/README.md).

References checked 2026-12-21: [WN3 Zarr layouts and client recipes](https://developers.google.com/weathernext/guides/gcs), [object list](https://cloud.google.com/storage/docs/json_api/v1/objects/list), [metadata/media/ranges](https://cloud.google.com/storage/docs/json_api/v1/objects/get), [Python Blob](https://cloud.google.com/python/docs/reference/storage/latest/google.cloud.storage.blob.Blob). See [handbook](../handbook.md) for pagination, transport examples, billing, retention and errors.

GET list illustration: `https://storage.googleapis.com/storage/v1/b/weathernext_3_0_0_ensembles/o?prefix=zarr%2Fpredictions.zarr%2F&maxResults=100&userProject=example-project`. `examples.json` contains a page with nextPageToken, metadata examples for all four layouts, and `http_permission_denied`. A missing object, quota failure or unsatisfiable range is not an empty forecast. See the handbook for 206/Content-Range and whole-object transport illustrations.
