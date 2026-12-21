# Evidence, choices and costs

All references checked 2026-12-21 UTC. Dates here are audit dates, not provider publication claims.

## Primary evidence

- [Catalog documentation](https://docs.overturemaps.org/getting-data/cloud-sources/): monthly release directories on S3/Azure, STAC discovery, archived editions, building and building_part partitions. PMTiles are inspection artifacts with unstable properties/availability. No retention SLA established. The guessed `/overture-catalog/` documentation URL failed; the linked `/cloud-sources/` page resolved.
- [Building schema v2.0.0](https://docs.overturemaps.org/schema/reference/buildings/building/): polygonal footprint, optional height/floors and provenance. [Building-part schema](https://docs.overturemaps.org/schema/reference/buildings/building_part/): parent linkage and vertical offsets. [Sources](https://docs.overturemaps.org/schema/reference/common/sources/): provenance list. Native fields are documented in the adjacent contract; our JSON representation is a selected decoded profile, not the complete upstream schema.
- [Python client guide](https://docs.overturemaps.org/getting-data/overturemaps-py/) and [Python API](https://github.com/OvertureMaps/overturemaps-py/blob/main/docs/python-api.md): bbox download and Arrow reader, optional GeoDataFrame, warnings and fallback behavior. The documented STAC failure fallback scans every file; the recipe converts that warning into an error to bound work.
- [DuckDB examples](https://docs.overturemaps.org/getting-data/duckdb/): remote Parquet SQL and spatial extension. One buildings example says Azure in prose but uses S3 in SQL; follow the concrete path and verify the chosen transport. Our query uses intersecting bounds, not a point-only xmin filter that could miss crossing footprints.
- [Quickstart](https://docs.overturemaps.org/getting-data/): Explorer can export visible GeoJSON; latest-based discovery is unsuitable for immutable replay. No independent supported public bbox REST API was evidenced by these docs.
- [Mirrors](https://docs.overturemaps.org/getting-data/data-mirrors/): partner copies may lag. CARTO maintains BigQuery/Databricks/Snowflake; Fused and Wherobots provide other access patterns. Field equivalence and version timestamps require per-platform investigation before use. No mirror API is recommended or represented as tested here.
- [Licensing](https://docs.overturemaps.org/attribution/#buildings): Buildings theme ODbL plus source-specific attribution. Preserve contributor/source records and assess redistribution obligations before publishing extracts. No retention prohibition was established; indefinite rights are not assumed. Synthetic fixtures contain no provider records.

## SDK selection

| Client / maintainer | Language and evidence | Authentication / licence / scope |
|---|---|---|
| overturemaps / Overture Maps Foundation | Python; [repository](https://github.com/OvertureMaps/overturemaps-py), [registry](https://pypi.org/project/overturemaps/), official CLI and API guides available at audit | MIT software; anonymous official files; `record_batch_reader` retrieves Arrow batches, optional GeoPandas and writers convert them. No subscription charge documented; storage/compute still cost resources. Exact package version not pinned/tested. |
| DuckDB / DuckDB project | SQL and Python; provider's maintained query examples cited above | Standard format/query client, not Overture SDK. Local process plus spatial/httpfs extensions; version/extension installation untested. Remote files need anonymous configuration. Software licence and exact latest release not independently audited here. |
| PyArrow | Python; return type in official Python API | Batch decoder/reader, not proof of independent Overture discovery support. Transitive client dependency; separate current licence/version audit outstanding. |
| Storage clients / partner SDKs | AWS CLI and AzCopy named by provider; vendor APIs for mirrors | Bulk transport only. No product field validation. Billable cloud execution and partner authentication require separate scope. |

Prefer official client for one exploratory bbox; use pinned file SQL for reproducible archived release queries. Search coverage was official access, API, repository and mirror documentation. No supported non-Python product SDK or standalone REST query service was established; absence is not proof none exists.

## Dry budget, no data calls

One lookup means one bounded area including both building and part partitions, all needed columns. Let n be catalog/listing/footer/range requests, B bytes read, R retained extract bytes, t CPU hours. These are unknown until authorized measurement; bbox output size is not scanned-byte size. Keep both site areas separate in accounting; two areas can double work. Retention below is seven daily extracts, not guaranteed provider retention.

| Route/tier | One lookup | Thirty daily lookups; seven-day retention | Currency, overage / eligibility |
|---|---|---|---|
| Anonymous official SDK/SQL spatial read | n requests; B transferred; R returned; t local CPU | 30n, 30B, 30R produced; peak 7R retained, at most 210R byte-days conservative envelope | No provider per-query tariff documented. Local CPU/network/disk prices unknown in USD at audit; no billing account in documented anonymous route. No published quota/reset/SLA found. Stop if budget unknown or warning expands scan. |
| Anonymous whole release files | n_full; F bytes; filter locally to R | Naive daily 30F; cache one unchanged release F plus 7R; compute 30t | F and request pricing unknown; never justify a global download with small R. Same local costs. |
| Local retained extract | 0 network; R read; t local CPU | 0 network; 30R local reads; 7R peak | Disk and CPU cost unknown, no API quota. Missing/too old/late receipts cause abstention. |
| Explorer manual export | Requests and transferred bytes unknown; output R | 30 interactive sessions; up to 7R | No account required per quickstart; browser resources unknown. No stable automation or coverage guarantees. |
| Registered cloud mirror/free allowance | n jobs; scanned Q bytes, returned R; compute t | 30Q scans, 30R returned, 7R retained | Free allowance scope/reset and billing eligibility unverified per platform. Trial credits are not baseline savings. |
| Paid mirror/self-hosted cloud query | Same Q/R/t dimensions plus egress E | 30 times request/compute/egress plus storage | USD estimate = 30(n*p_request + Q*p_scan + t*p_cpu + E*p_egress) + storage_byte_days*p_storage. Every price unknown at audit; no spend authorized. |

HTTP status/error body, retry count, quota reset and latency contracts are not specified for building records. Treat storage denial/not-found, truncation, schema mismatch, unavailable catalog, or SDK exception as failed retrieval, never an empty map. On throttling use bounded backoff only after a budget decision; current recipe stops. A cache preserves exact bytes/metadata, but cannot prove changed structures remain accurate. There is no justified empty-obstruction fallback. A partner mirror could reverse the choice only after matching source release, parts, provenance and bounded cost evidence.
