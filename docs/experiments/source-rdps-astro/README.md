# RDPS astronomy contracts

Research for #62 and parent #50, checked 2026-12-21 UTC. The [original comparison](research.md) preserves route, SDK and budget findings. The new [file interface guide](download/README.md) supersedes its uncertainty about filenames and categorical values using the provider documentation source.

| Route | Contract | Coverage |
|---|---|---|
| HTTPS GRIB2 | [Guide](download/README.md), [OpenAPI](download/openapi.json), [examples](download/examples.json), [recipe](download/recipes.py) | Documented file GET and synthetic native sidecar |
| AMQP | [File guide](download/README.md) | Notification topic/envelope unverified, no HTTP API invented |
| Public display | [Research](research.md) | Manual page, no verified stable numerical API |
| Local fixture | [Fixture](fixture.json), [native example](download/native.json) | Synthetic records and local reader |

[Route inventory](routes.csv) retains cost and availability limits. SEEI and TRSP both use category indexes 0–5. Current files, SDK field parity, media types and error bodies remain untested. Binary examples are markers for schema validation, not valid GRIB payloads.

Run `python3 -B docs/experiments/source-rdps-astro/proof.py` offline. For OpenAPI body validation use the shared tool command in the file guide. The proof retains the cutoff, missing, stale and fallback cases and adds a local reader failure case. No remote request occurs.

**Defer numerical ingestion.** The [availability review](availability.md) distinguishes the stale-feed audit from current documentation and describes archive limits and the two-site replay. The [route recommendations](dispositions.csv) retain the manual display as context and local fixtures for regression. No current payload delivery or forecast skill was verified.

The [comparable cost table](costs.md), added on 2026-12-21, covers each route's requests, returned and locally read bytes, monthly workload, retention, quotas and billing unknowns. Local fixture network terms are inapplicable. The revised fallback proof injects unavailable and over-quota acquisition outcomes while retaining an eligible primary candidate, then verifies cache selection and abstention for unusable caches. All three PASS lines were reproduced. These checks establish synthetic control behavior only.
