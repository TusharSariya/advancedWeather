# WeatherNext through BigQuery

[Back to landing page](../README.md). [OpenAPI](openapi.json), [operation-bound examples](examples.json), [GoogleSQL and Python recipe](recipes.py).

Four operations cover jobs.query, jobs.insert, jobs.get and jobs.getQueryResults. `sql(project, dataset)` is local-only and returns concrete parameterized GoogleSQL. `bigquery_summary(project, dataset, location, maximum_bytes, execute=False)` makes a dry-run service request when explicitly called; `execute=True` submits a real query. Neither is run by default. Supply your own allowlisted linked dataset/project and actual job location; the example project is synthetic.

The SQL projects site, init_time, geography WKT, valid time, hours and total_cloud_cover_mean. It finds the nearest center within 15 km per site/hour for two points and hours 1–3. Missing candidates yield missing rows. This is a sampling choice, not interpolation. Result schema.fields and rows.f/v follow this projection; another SELECT produces different fields. Native source rows have repeated forecast records, whereas this SELECT flattens them. TIMESTAMP wire values are Unix-seconds strings; the SDK yields typed Row values including datetimes.

Every example names a method, operation and request/response direction. In particular Job request bodies appear only under jobs.insert requestBody; pending/running/error Job responses appear only under their declared status operation. A request-only query-job overlay requires SQL for this pilot, without imposing request requirements on native Job responses. `dryRun` belongs in configuration for jobs.insert and top-level for jobs.query.

Maximum bytes billed bounds scan, not every ancillary charge. Poll until DONE, check errorResult, then page results until pageToken is absent; jobComplete=false is not an empty weather result. All response values are synthetic; actual entitlement, scan size and query success are unverified.

Validation: `python -B scripts/source_contracts/validate.py docs/experiments/source-wn3/bigquery` after [shared setup](../../../../scripts/source_contracts/README.md).

References checked 2026-12-21: [WN3 schema](https://developers.google.com/weathernext/guides/bigquery), [query](https://cloud.google.com/bigquery/docs/reference/rest/v2/jobs/query), [insert](https://cloud.google.com/bigquery/docs/reference/rest/v2/jobs/insert), [status](https://cloud.google.com/bigquery/docs/reference/rest/v2/jobs/get), [paged results](https://cloud.google.com/bigquery/docs/reference/rest/v2/jobs/getQueryResults). See [handbook](../handbook.md) for scopes, billing and failure handling.

GET illustration: `https://bigquery.googleapis.com/bigquery/v2/projects/example-project/queries/synthetic-job?location=US&maxResults=100&timeoutMs=1000`. Use the real job's location and response pageToken for subsequent pages. The examples include pending/running/DONE-error jobs and `http_permission_denied` for HTTP failure. Submission and polling examples are intentionally separate.
