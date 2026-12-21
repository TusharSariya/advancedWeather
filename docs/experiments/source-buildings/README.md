# Overture Buildings access contract

Research for #85, parent #50; checked 2026-12-21 UTC. Documentation and synthetic fixtures only. No provider payload was requested. Recommended baseline: official `overturemaps` Python client for bounded exploration, then a pinned local GeoParquet extract with recorded receipt for replay. Consumer #21 must abstain from a clear-horizon conclusion when height, parts, coverage or provenance are unresolved.

| Route | Role and shape | Contract / limitation |
|---|---|---|
| Official GeoParquet release on S3 or Azure | Source of record; partitioned building and building_part files | [Native contract, schema and recipes](native/README.md); anonymous access documented, local resource costs remain |
| Official Python bbox extraction | Client over those files; Arrow batches, GeoJSON or GeoParquet | Same native contract; latest discovery is mutable; reject automatic full-scan fallback |
| DuckDB spatial query | Local SQL over release files, not an HTTP SQL API | [Query recipe](native/query.sql); retain all native columns and file identity |
| STAC catalog | HTTP JSON file discovery, no server-side bbox search | [Independent OpenAPI](catalog/openapi.json), [guide](catalog/README.md), [examples](catalog/examples.json) |
| Explorer extract / PMTiles | Manual visual inspection | Not a dependable production source or complete obstruction record |
| Partner mirrors | BigQuery, Databricks, Fused, Snowflake, Wherobots | Candidate equivalents only; deployment, account costs and precise API contracts unverified |
| Retained local extract | Primary replay and outage fallback | No network protocol; preserve release, original receipt and source fields |

[Route inventory](routes.csv), [research and cost ledger](research.md), [synthetic fixture](fixture.json), [offline proof](proof.py). This is one source package with one specification for its evidenced catalog HTTP operation. GeoParquet and SDK methods are described as native interfaces, not fictitious REST endpoints. Mirror APIs and full cloud-storage REST contracts remain explicit gaps, not certified integrations.

## Temporal handoff to #16 and #21

Static buildings do not fit #16's forecast/observation `kind` enum. A future static-context contract is required; do not relabel buildings as forecasts. Map provider=Overture, product=buildings, product_version=release directory, feature version to its own revision namespace, geometry to spatial footprint, height units=m, floors=count. Preserve `id`, `building_id`, `sources`, original file/row identity and CRS metadata. `sources.update_time` describes source updates, not publication or receipt. Release date is an edition label, not a UTC publication instant. Issue, publication, validity/physical epoch and revision-order semantics remain unknown unless independently evidenced. Run/member/forecast target are inapplicable. First complete receipt, content identifier, checksum, receipt event and selection manifest are adapter-generated; never backdate them. Rights and retention require attribution review. Vertical datum is unresolved; height is not absolute terrain elevation. Keep unknowns explicit.

The fixture's decision is 2027-01-10T00:00:00Z (Jan 9 20:30 America/St_Johns), target 02:00Z. Coordinates are fictional examples near St. John's and Whitbourne. Neither fixture nor documentation establishes coverage then. A measured 8 m fixture has separate synthetic measurement evidence; the provider's numeric height alone does not certify measurement. The proof preserves the source and release, rejects late/unknown receipts, leaves storeys-only heights unknown, and uses eligible cached data during an unavailable or over-quota primary. Fallback may change 12 m to 8 m; it must be reported, never silently called equivalent.

## Reproduce

```sh
python3 -B docs/experiments/source-buildings/proof.py
# With the shared validation environment described in scripts/source_contracts/README.md:
python -B docs/experiments/source-buildings/validate.py
python -B scripts/source_contracts/validate.py docs/experiments/source-buildings/catalog
```

Expected and actual on 2026-12-21: offline proof and schema positive/negative cases pass; catalog examples pass shared validation. CSV structure, local Markdown links and `git diff --check` pass. No live compatibility, measured forecast skill, footprint completeness or cost measurement is claimed. Next owner: #21 to specify acceptable obstruction evidence; #16 to consider static-context gaps. Reconsider primary choice after authorized coverage sampling, measured byte budgets and pinned-client release tests.

## Availability extension

Keep bounded official exploration and pinned static context. The [availability review](availability.md) establishes the documented 60-day public retention limit and distinguishes editions from future predictions. The [route dispositions](dispositions.csv) keep three routes, retain two fallbacks, defer two mirror tiers and reject Explorer for complete automated obstruction evidence. The extended offline proof checks route integrity and two-site receipt and identity failures.
