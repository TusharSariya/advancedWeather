# WeatherNext 3 service index

One standalone OpenAPI 3.1 specification per real Google service. No combined specification or fictional WeatherNext HTTP API.

| Service | Specification | Synthetic native examples | Workflows |
|---|---|---|---|
| Earth Engine | [OpenAPI](earthengine.openapi.json) | [JSON](earthengine.examples.json), [CSV export](export-example.csv) | Interactive summary, export and status |
| BigQuery | [OpenAPI](bigquery.openapi.json) | [JSON](bigquery.examples.json) | SQL, jobs, polling, paginated results |
| Cloud Storage | [OpenAPI](storage.openapi.json) | [JSON](storage.examples.json), [decoded arrays](decoded-example.json) | Metadata, list, range, whole objects/stores |

Read the [request handbook](API.md), [SDK recipes](recipes.py), and [four storage layouts](arrays.md). All examples are synthetic. Specs are validated independently; no SDK service request was executed.
