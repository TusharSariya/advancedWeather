# Provider-native request handbook

Checked 2026-12-21 UTC. The [independent service specifications](README.md) cover a selected surface of **real Google APIs**, not a proposed WeatherNext endpoint. It includes nine operations and the transitive provider schemas they use. [SDK recipes](README.md) are opt-in Python functions; only EE expression construction was exercised offline with mocked initialization. No live behavior or entitlement is verified. [Native arrays](cloud-storage/formats.md) explain binary payloads independently of HTTP.

## Quickstart and route matrix

1. Read the existing research cost/licence sections. Obtain appropriate WeatherNext allowlisting, service IAM, project registration/subscription and explicit billing authorization first.
2. Select a route below. Configure your own project, linked BQ dataset/location or export bucket. Never put tokens in source code. SDKs use credentials configured outside this repository; EE initialization requires an authenticated account.
3. Read the recipe before calling it. Even dry-run estimation and storage metadata are remote operations; no recipe is run by default. Use isolated client environments with compatible versions, not this repository's dependencies.
4. Preserve run, valid time, native units and completeness. Reject summary-to-member substitution. A returned HTTP 200 is not necessarily a completed job or complete forecast.

| Need | Recipe / HTTP operation IDs in OpenAPI | Returned data |
|---|---|---|
| Two-point summary | `earth_engine_summary` / `earthengine_projects_value_compute` | Python dictionary from server computation, with features and copied image properties |
| Summary export | `earth_engine_export` / `earthengine_projects_table_export`, `earthengine_projects_operations_get` | Long-running operation, then files in your bucket; fetch via GCS |
| SQL summary | `bigquery_summary` / `bigquery_jobs_insert`, `bigquery_jobs_get`, `bigquery_jobs_getQueryResults`; direct `bigquery_jobs_query` alternative | Query job and paged `f`/`v` rows on wire; SDK RowIterator converts them to Python values |
| Member trajectory | `canonical(statistics=False)` / `storage_objects_get` | Zarr metadata and compressed range bytes; xarray decodes coordinates and values |
| Summary array | `canonical(statistics=True)` / same HTTP | Same format without member axis |
| Spatial/global data | GCS list + get; paths in arrays.md | Many objects, never one geographic JSON response |
| Whole object/store | `object_bytes`; `Client.list_blobs` then generation-pinned downloads | Object bytes; complete store requires every relevant metadata/chunk object |

## HTTP request mechanics

All requests use HTTPS and `Authorization: Bearer <runtime OAuth access token>`. OpenAPI declares cloud-platform scope, a supported broad scope; IAM and product entitlement are additional checks. Scope does not grant access by itself. Request bodies for POST are JSON with `Content-Type: application/json`. Provider-specific required descriptions remain in schema documentation; Discovery does not encode every semantic constraint as JSON Schema `required`.

**Storage.** `GET /storage/v1/b/{bucket}/o` accepts prefix, delimiter, maxResults and pageToken; consume nextPageToken until absent, including pages with no items. `GET /storage/v1/b/{bucket}/o/{object}` defaults to metadata; `alt=media` returns bytes. Percent-encode the entire object name as one path segment, including slashes. Use `userProject` for requester billing. Pin `generation`/`ifGenerationMatch` when switching from metadata to media. `Range: bytes=0-1023` is an illustrative first-1024-byte request, not a valid universal Zarr chunk. A 206 must have matching Content-Range; reject unexpected whole-object responses if they breach the cap. 416 means reconcile range and object version. Metadata `size`, `generation`, `metageneration` are decimal strings, timestamps RFC3339, checksums encoded strings. A successful list is not a run readiness test. Sources: [get](https://cloud.google.com/storage/docs/json_api/v1/objects/get), [list](https://cloud.google.com/storage/docs/json_api/v1/objects/list).

**BigQuery.** SDK Client.query normally inserts a job; its default does not mean jobs.query was used. `POST /bigquery/v2/projects/{projectId}/jobs` wraps SQL in `configuration.query`; `POST .../queries` accepts QueryRequest directly. Use GoogleSQL (`useLegacySql:false`), named TIMESTAMP parameter `run`, location, maximumBytesBilled and explicit project. In jobs.insert the byte cap belongs in configuration.query; dryRun belongs in configuration. QueryRequest uses both at top level. Poll jobs.get until status.state DONE; DONE with errorResult is failure. Read getQueryResults with matching location and pageToken; `jobComplete:false` means poll, not empty forecast. Repeat until no pageToken. totalRows and totalBytesProcessed are decimal strings; rows are positional `f:[{v:...}]` aligned with schema.fields. Repeated records nest arrays of v/f wrappers. SQL NULL is represented by null, not zero. SDK timestamp values become timezone-aware datetime objects. Source: [query](https://cloud.google.com/bigquery/docs/reference/rest/v2/jobs/query), [results](https://cloud.google.com/bigquery/docs/reference/rest/v2/jobs/getQueryResults), [WN3 table schema](https://developers.google.com/weathernext/guides/bigquery).

The recipe filters initialization and geography before selecting three hours. It picks one nearest center within 15 km per site/hour; a missing candidate yields missing rows. Check for exactly six rows. This is a stated sampling choice, not interpolation or an exact location forecast. LIMIT alone cannot protect the scan. Estimate with dryRun, then enforce maximumBytesBilled; refuse over-budget estimates and account for retries/polling and destination retention.

**Earth Engine.** Compute uses `POST /v1/{project}/value:compute` where project is `projects/PROJECT_ID`. The body is a serialized Expression DAG, not a GeoJSON query. Use the EE SDK serializer rather than building that DAG by hand. The response wraps a `result`; SDK getInfo unwraps it. EE image properties are copied explicitly in the recipe; reduction drops them otherwise. Cloud mean is selected by semantic band name, not guessed B-number. Scale 11132 m is an illustrative sampling scale; exact native pixel sampling/projection must be validated before comparing grids.

Export uses table:export with expression and fileExportOptions (CSV/cloudStorageDestination). It returns Operation.name, done, metadata, and either response or error when finished. Poll the **returned operation name** with operations.get; do not fabricate an ID. SDK Task.status exposes its own task states such as READY/RUNNING/COMPLETED/FAILED, not the raw Operation shape. Export completion is not data: list the destination prefix and retrieve every output file through GCS. No universal signed result URL is promised. Sources: [compute](https://developers.google.com/earth-engine/reference/rest/v1/projects.value/compute), [export](https://developers.google.com/earth-engine/reference/rest/v1/projects.table/export), [WN3 EE fields](https://developers.google.com/weathernext/guides/earth-engine).

## Errors, limits and examples

[Service examples](README.md) are fabricated service-shaped messages, not observations. Error body example: `{"error":{"code":403,"message":"Synthetic permission denial","status":"PERMISSION_DENIED"}}`. Stop on 401/403 entitlement failures; a quota reason can also accompany 403. Bound retry count and elapsed time for 429/5xx, respect Retry-After when present, and do not submit duplicate exports/jobs after an ambiguous timeout. Check errorResult/Operation.error even on HTTP 200. Never silently return an older run as current.

EE quotas and budget, BQ billed scan, GCS request/retrieval/egress charges all remain relevant even for tiny returned results. A list page limit, a byte range or a six-row result is not a monthly spending cap. The initial report contains symbolic 30-day estimates; no measured budget is supplied here.

## Specification provenance and verification

Each operation has a dated x-evidence link to official Discovery. Native schemas are derived transitively from Google Discovery revisions earthengine 20261215, storage 20261215 and bigquery 20261203. The [offline converter](generate.py) accepts downloaded public discovery JSON; it makes no requests. It removes Discovery-only annotations/defaults, rewrites refs and adds media/error responses. It retains provider descriptions and optional fields, so this is a service subset, not an exhaustive semantic validator. Google public API documentation/schema attribution: Google, [site policies](https://developers.google.com/terms/site-policies). Discovery JSON was fetched as public documentation, never through authenticated data operations. Web retrieval of the BQ discovery URL failed; ordinary public HTTPS retrieval succeeded, cross-checked against REST references.

Run the [validator](validate.py) in an isolated environment containing openapi-spec-validator and jsonschema. It validates OpenAPI structure, local references, synthetic examples and a deliberately invalid field type. Standard-library proof.py remains the no-dependency trajectory check. SDK recipes are syntax checked; EE expression construction additionally runs offline with packaged test algorithms and blocked sockets; authentication, SDK version compatibility, real response shape, native dtype/codec metadata and charges remain unverified. These gaps do not authorize execution.

Additional REST references checked 2026-12-21: [jobs.insert](https://cloud.google.com/bigquery/docs/reference/rest/v2/jobs/insert), [jobs.get](https://cloud.google.com/bigquery/docs/reference/rest/v2/jobs/get), [operations.get](https://developers.google.com/earth-engine/reference/rest/v1/projects.operations/get), [storage Blob SDK](https://cloud.google.com/python/docs/reference/storage/latest/google.cloud.storage.blob.Blob), [EE export SDK](https://developers.google.com/earth-engine/apidocs/export-table-tocloudstorage). Operation names may have a multi-segment suffix under operations/**; follow the returned name verbatim rather than allowing a generic OpenAPI client to encode its slashes. The explicit OpenAPI operationId parameter models the common single-ID case.

Regeneration: `python3 -B docs/experiments/source-wn3/generate.py DISCOVERY_DIRECTORY` reads the three public discovery files and committed per-service examples, refines paths and required fields, and writes all three standalone specs deterministically. There is no combined output. Request/response examples remain curated source fixtures.


## Matched output examples

The service examples contain six BQ rows and six EE features for the recipe's two sites and three hours. BQ field order matches the SQL projection; timestamps in f/v cells are Unix-seconds strings. Illustrative WKT uses requested points for readability, not verified selected grid centers. The SDK returns actual selected centers. EE reduction explicitly names the cloud output. Missing ingestion time is omitted in JSON and blank in the [CSV example](earth-engine/export-example.csv). [Decoded arrays](cloud-storage/decoded-example.json) preserve sample 7 versus no-member statistics; requested coordinates are explicitly distinct from unverified native selected coordinates.

A GCS metadata example with size 1024/generation 1 pairs with an illustrative request for `zarr%2Fpredictions.zarr%2Fzarr.json?alt=media&generation=1&userProject=example-project`, `Range: bytes=0-127`. Expected synthetic response: 206, `Content-Range: bytes 0-127/1024`, `Content-Length: 128`. Those bytes would be an incomplete JSON fragment, not a complete metadata document. Omit Range to request the full object: 200 with 1024 bytes. Chunk objects return binary bytes. These are transport examples, not actual provider sizes.

For whole-store transfer use `client.list_blobs(client.bucket(bucket,user_project=project), prefix=exact_prefix, page_size=100)` and consume iterator pages. Record size and generation for each entry, enforce an aggregate cap, then use generation-pinned downloads. A per-object cap alone cannot bound a whole store. Maintain original key paths in the local directory. Live mutations can invalidate the manifest; restart only under an approved retry budget.

Validation on 2026-12-21: all three specs independently pass openapi-spec-validator in an isolated temporary environment; native examples pass JSON Schema, invalid boolean fails, six-row BQ/EE/CSV shapes match, Python syntax and offline trajectory proof pass. Validation uses a local referencing.Registry and rejects remote references before structural validation. earthengine-api 1.7.57 was installed only in the temporary validator environment to generate EE expressions offline. No service execution occurred.


The EE POST examples are actual serialized expressions for the recipe's WN3 collection, run, two sites and three leads. [Offline generation](earth-engine/serialize_example.py) uses earthengine-api 1.7.57 packaged ApiTestCase algorithms, mocks initialization and blocks sockets. Export task configuration is serialized without starting the task. This validates expression construction, not server execution or dataset access. The API algorithm fixture may lag the service; regenerate and revalidate when updating clients.

Concrete GET examples (synthetic project/job identifiers; same OAuth and billing prerequisites):

```text
GET https://storage.googleapis.com/storage/v1/b/weathernext_3_0_0_ensembles/o?prefix=zarr%2Fpredictions.zarr%2F&maxResults=100&userProject=example-project
GET https://storage.googleapis.com/storage/v1/b/weathernext_3_0_0_ensembles/o?prefix=zarr%2Fpredictions.zarr%2F&maxResults=100&pageToken=synthetic-next&userProject=example-project
GET https://bigquery.googleapis.com/bigquery/v2/projects/example-project/jobs/synthetic-job?location=US
GET https://bigquery.googleapis.com/bigquery/v2/projects/example-project/queries/synthetic-job?location=US&maxResults=100&timeoutMs=1000
GET https://earthengine.googleapis.com/v1/projects/example-project/operations/synthetic
```

Replace page tokens only with the previous response token; location must match the actual job, not this illustration. Each EE projectId parameter accepts an ID without a projects/ prefix; the literal path supplies that prefix.
