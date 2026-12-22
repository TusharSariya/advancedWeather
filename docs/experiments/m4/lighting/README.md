# Retained directional lighting

Refs #471. The Lighting panel reads native daily Black Marble and monthly or annual VIIRS from the local cache. Choose a public town, product date and true-north bearing. Eligible cells appear as map points. The pixel inspector preserves raw radiance, quality, snow, age and gap-filled fields. Sector means use native spherical cell areas and four distance bands. Invalid or missing records return unavailable.

The local /sector API supports the shared source views. The /snow API returns MODIS MOD10A1 V6.1 native NDSI, QA, algorithm flags and classification with sinusoidal cell corners transformed into WGS84. NDSI is an index. QA 0/1 defines strict eligibility, while QA 2 remains inspectable. Snow and radiance have no qualified overlapping pair in the retained matched dates. No brightness adjustment follows.

The [retained VIIRS evidence](../../26-viirs-coverage/README.md) defines native masks, units and aggregation. Terrain source height and scattered-light propagation remain unknown. No ground photometry is required. The existing terrain view retains the separate coarse horizon and fine terrain records.

Runtime uses read-only SQLite and standard-library decoding. Source identity, dates, rights, digest and expiry gate the records. Real retained cells are distinct from injected failure responses. This implementation made no downloads or cache writes and cost $0.

Run the standard local launcher with the permitted retained cache, then run node poc/map/e2e/m4/lighting/check.mjs with BASE_URL pointing to that server. Also run the production build and repository tests. Parent orchestration separately compares all 96 source sectors against #404.

Daily VNP46A2 dates are January 1 and August 1 in 2025 and 2026. Monthly VCMCFG dates are April 1 and August 1 in those years. Annual V22 windows are 2023 and 2024. The independent review matched 96 sectors and 384 distance bands to #404. MODIS review matched all 48,020 native pixels, including 4,943 with strict quality eligibility.

[MOD10A1 documentation](https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD10A1) defines the index, quality flags and classes. The root snow capture used 30 requests, 1,034,496 bytes and USD 0. Retained records expire after seven days, bounded by their original expiry. VIIRS capture accounting remains in #404. No lifetime is extended by viewing.

The revised panel lists actual product dates, preserves the selected town and provides a numerical radiance colour legend and sample zoom. Missing values read unknown. Daily and annual browser paths passed at both widths. Run PYTHONPATH=poc/map/server python3 -B -m m4.lighting.check for real-window, wrap, identity, expiry and malformed-mask regressions. Terrain attenuation remains unknown.
