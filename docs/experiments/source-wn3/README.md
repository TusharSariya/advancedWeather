# WeatherNext 3 access contracts

A documentation-only pilot for #51, parent #50, checked 2026-12-21 UTC. Start with the service you intend to use. Each folder contains an independent OpenAPI 3.1 specification, operation-bound examples and an opt-in Python recipe. These describe selected real Google operations, not a dedicated WeatherNext API or a new normalized weather schema.

| Service | Start here | Spec and examples | Use |
|---|---|---|---|
| Earth Engine | [Guide and recipe](earth-engine/README.md) | [OpenAPI](earth-engine/openapi.json), [examples](earth-engine/examples.json) | Interactive surface summaries, export/status/result |
| BigQuery | [Guide and recipe](bigquery/README.md) | [OpenAPI](bigquery/openapi.json), [examples](bigquery/examples.json) | GoogleSQL, jobs and paginated summary results |
| Cloud Storage | [Guide and recipe](cloud-storage/README.md) | [OpenAPI](cloud-storage/openapi.json), [examples](cloud-storage/examples.json) | Full members or summaries through canonical/spatial Zarr, metadata/ranges/whole objects |

Full members are available through ensemble storage; EE/BQ summary statistics cannot substitute for member 7. Read [shared request mechanics and cost guards](handbook.md), [original route/cost research](research.md) and [route inventory](routes.csv). All example weather values and response messages are synthetic. Field names in computed EE results and BQ query projections depend on the expression/selectors/SQL; these examples are not universal response shapes. Actual access, entitlement, live response compatibility, compressed sizes and costs remain unverified.

**Recommendation for the two-site pilot — Keep WeatherNext 3.** Prioritize canonical member access and an eligible Earth Engine summary baseline, subject to access, cost and completeness checks. [Availability and route review](availability.md) explains future horizons, historical coverage, replay limits and when each recommendation changes. [dispositions.csv](dispositions.csv) keys all 12 existing route/tier entries to 2 Keep, 1 Historical only, 3 Fallback and 6 Deferred recommendations. These are research priorities.

## Offline validation

First create an isolated environment following the [shared tools setup](../../../scripts/source_contracts/README.md). From the repository root, using that environment's Python:

```sh
python -B docs/experiments/source-wn3/validate.py
python -B scripts/source_contracts/validate.py docs/experiments/source-wn3/earth-engine
python -B -m unittest discover -s scripts/source_contracts -v
```

The first command validates all three services, operation/direction/status-bound body examples, WN3-specific positive/negative checks and the original [trajectory proof](proof.py). The second command can target any service folder. The original no-dependency command remains `python3 -B docs/experiments/source-wn3/proof.py` with [fixture.json](fixture.json). No validation command invokes a cloud service.

## Optional generation

Use [generate.py](generate.py) with an existing directory containing public `earthengine-discovery.json`, `bigquery-discovery.json` and `storage-discovery.json` documentation. The command makes no requests:

```sh
python -B docs/experiments/source-wn3/generate.py DISCOVERY_DIRECTORY
```

It uses the reusable [Discovery converter](../../../scripts/source_contracts/google_discovery.py) and the committed per-service examples, applies WN3-specific operation/path constraints and writes the three standalone specs. There are no combined or intermediate files. Optional EE expression regeneration is documented in its service folder. Regenerating twice from the same inputs must be byte-identical; a newer discovery revision requires review.

Other agents can reuse the [shared validation and example tools](../../../scripts/source_contracts/README.md) with their own folders without editing shared configuration. Dataset-specific recipes, operation choices, fixtures and scientific checks stay here. This work makes no provider data requests, performs no deployment and makes no measured forecast-skill claim.
