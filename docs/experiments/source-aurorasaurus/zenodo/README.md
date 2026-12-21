# Archive record discovery

Checked 2026-12-21 against the [official REST guide](https://developers.zenodo.org/#retrieve). GET /api/records/16783265 with Accept application/json and an identifying User-Agent requests the published archive record. Public retrieval is illustrated without authentication. No body or pagination applies to this operation.

[OpenAPI](openapi.json) and [examples](examples.json) cover selected metadata and optional file links. Success and missing-record examples are synthetic. Optional properties remain optional and additional fields are preserved. Exact current record representation and files were not fetched. Confirm the returned edition, access rights and file links before downloading. Never construct a CSV URL from an assumed filename. The archive API cannot supply current citizen reports.

The provider documents Python Requests transport. [Recipe](recipes.py) prints a request plan and parses local metadata. No network runs. A dedicated maintained product SDK was not verified. Metadata creation/update times cannot replace local receipt or observation time. File links identify separate retrieval operations whose redirects, content type and access rules remain untested.

For each lookup add one metadata request and M response bytes to the parent budget. Quota and retry ceilings remain unverified. Stop on 403/404, or use bounded retry after 429/5xx only in a future authorized adapter. Preserve a pinned cached record when usable. Download rights remain separate from discovery.
