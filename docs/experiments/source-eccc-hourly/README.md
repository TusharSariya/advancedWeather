# ECCC hourly access contracts

Checked 2026-12-21 UTC, issue #54, parent #50. Documentation contracts and synthetic examples only.

| Route | Contract | Use and gap |
|---|---|---|
| GeoMet station discovery and hourly pages | [Guide](geomet/README.md), [OpenAPI](geomet/openapi.json), [examples](geomet/examples.json), [recipe](geomet/recipes.py) | One independent OGC API; native GeoJSON envelope, unresolved collection field details |
| Historical Climate CSV/XML | [File guide](bulk-files/README.md), [synthetic CSV](bulk-files/sample.csv), [reader](bulk-files/reader.py) | Portal export; no verified stable download API contract |
| Local receipt cache | [Fixture](fixture.json), [proof](proof.py) | Synthetic cutoff/fallback; no HTTP API |

[Original research](research.md) preserves the route/cost comparison, SDK selection, licence evidence and #16 gaps. [Route inventory](routes.csv) separates documentation support from real availability. Prefer OWSLib for bounded archive queries. Abstain from live availability claims until latency, receipt and native field parity are validated.

From the repository root run `python3 -B docs/experiments/source-eccc-hourly/proof.py`. With the shared validator available on master and its isolated dependencies, run `python -B scripts/source_contracts/validate.py docs/experiments/source-eccc-hourly/geomet`. Older branches may use a read-only extraction of the shared scripts outside the checkout. Regenerate using `python -B docs/experiments/source-eccc-hourly/generate.py DIRECTORY_CONTAINING_CONTRACTS_PY`. No generator or proof performs service requests.

Validation passed: original cutoff/fallback tests, bulk reader success/missing-header failure, native envelope checks, OpenAPI and four method/status-bound synthetic bodies, relative links, CSV and whitespace checks. Validation is not evidence of actual service compatibility or measured weather skill.

The [availability review](availability.md) recommends historical observation labels, station discovery and synthetic cutoff tests, with conditional bulk fallback. [Dispositions](dispositions.csv) cover every route. Prune these observations from future prediction inputs. The November 2026 audit establishes field counts only, not receipt timing or Whitbourne coverage.
