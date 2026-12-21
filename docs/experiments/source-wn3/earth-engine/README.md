# WeatherNext through Earth Engine

[Back to landing page](../README.md). [OpenAPI](openapi.json), [operation-bound examples](examples.json), [Python recipes](recipes.py), [CSV output example](export-example.csv).

The three operations are value:compute, table:export and operations.get. Recipes use the 0.1-degree surface-statistics collection, a documented run string, two illustrative sites and hours 1–3. `earth_engine_summary(project)` returns a Python dictionary; the HTTP result wraps it in `result`. `earth_engine_export(project, bucket)` starts an export only when explicitly called and returns a Task. Poll its status, then list and fetch destination files using the [storage operations](../cloud-storage/README.md). Default execution/import performs no request.

Cloud output is explicitly selected as `total_cloud_cover_mean`. The reducer output is named explicitly and the original run/end/lead/ingestion properties are copied. Computed result fields are expression-dependent, not a fixed WeatherNext JSON endpoint. Missing ingestion metadata stays missing/blank. Sampling at 11132 m is illustrative; projection and exact selected pixels need live validation.

POST examples contain real SDK-serialized expression graphs for the recipe, generated entirely offline with earthengine-api 1.7.57 packaged test algorithms and sockets blocked. They do not prove server execution. To regenerate in an isolated environment with that optional package: `python -B docs/experiments/source-wn3/earth-engine/serialize_example.py`, then run the root generator with local Discovery inputs. No export is started by the serializer.

Validation: `python -B scripts/source_contracts/validate.py docs/experiments/source-wn3/earth-engine` from repository root after [shared setup](../../../../scripts/source_contracts/README.md).

References checked 2026-12-21: [WN3 collection and image properties](https://developers.google.com/weathernext/guides/earth-engine), [compute](https://developers.google.com/earth-engine/reference/rest/v1/projects.value/compute), [export](https://developers.google.com/earth-engine/reference/rest/v1/projects.table/export), [operation status](https://developers.google.com/earth-engine/reference/rest/v1/projects.operations/get). Authentication, IAM, project registration, WeatherNext entitlement and quotas remain separate gates. See the [handbook](../handbook.md) for scopes, errors and asynchronous handling.

Status GET illustration: `https://earthengine.googleapis.com/v1/projects/example-project/operations/synthetic`. Use the real returned operation name. The examples include unfinished/completed operations, a service-level operation error and `http_permission_denied` for the default HTTP error response. A 200 with Operation.error is a failure.
