# Retained directional lighting

Refs #471. The Lighting panel reads native daily Black Marble and monthly or annual VIIRS from the local cache. Choose a public town, product date and true-north bearing. Eligible cells appear as map points. The pixel inspector preserves raw radiance, quality, snow, age and gap-filled fields. Sector means use native spherical cell areas and four distance bands. Invalid or missing records return unavailable.

The local /sector API supports the shared source views. The /snow API returns MODIS MOD10A1 V6.1 native NDSI, QA, algorithm flags and classification with sinusoidal cell corners transformed into WGS84. NDSI is an index. QA 0/1 defines strict eligibility, while QA 2 remains inspectable. Snow and radiance have no qualified overlapping pair in the retained matched dates. No brightness adjustment follows.

The [retained VIIRS evidence](../../../26-viirs-coverage/README.md) defines native masks, units and aggregation. Terrain source height and scattered-light propagation remain unknown. No ground photometry is required. The existing terrain view retains the separate coarse horizon and fine terrain records.

Runtime uses read-only SQLite and standard-library decoding. Source identity, dates, rights, digest and expiry gate the records. Real retained cells are distinct from injected failure responses. This implementation made no downloads or cache writes and cost $0.

Run the standard local launcher with the permitted retained cache, then run node poc/map/e2e/m4/lighting/check.mjs with BASE_URL pointing to that server. Also run the production build and repository tests. Parent orchestration separately compares all 96 source sectors against #404.
