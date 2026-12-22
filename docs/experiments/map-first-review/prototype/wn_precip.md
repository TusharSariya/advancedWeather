# WeatherNext 3 precipitation

The offline adapter reads qualified local statistics snapshots and converts the provider mean of `total_precipitation_1hr` from metres to millimetres. Each value describes the hour ending at its UTC timestamp. It is an ensemble mean amount. Zero remains dry and missing values remain unavailable.

The [provider field guide](https://developers.google.com/weathernext/guides/faq) specifies hourly intervals. The [statistics store guide](https://developers.google.com/weathernext/guides/gcs) documents the separate precomputed distribution store without Requester Pays. Metadata checked December 22, 2026 confirmed metre units, realization mean, a 0.1 degree grid and 48-hour inner chunks. Readiness coordinates confirmed all 360 hours for the December 22 00 UTC run.

One bounded session retained metadata, coordinate arrays and eight compressed chunks. Private snapshots cover 360 hours and retain parent digests, full source receipt and the minimum parent expiry. The western part outside the retained native chunk remains masked. Both illustrative town cells are within the chunk. Runtime verifies retained parent integrity and expiry and never fetches a missing object.

Run `PYTHONPATH=poc/map/server python3 -B -m unittest discover -s docs/experiments/map-first-review/prototype -p test_wn_precip.py` for synthetic interval, mask and unit tests. Use `grid('precipitation',1)` or `grid_at('precipitation','2026-12-23T01:00:00Z')` with the retained private cache. Acquisition scripts and records stay private. The raw member ensemble was not used for this product.

Capture accounting recorded 23 requests and 2,635,589 bytes at $0. Range responses were not pinned to an object generation. Parent digests verify the retained bytes but cannot establish immutable generation consistency across the original footer and payload requests. That transport limitation remains open for independent acceptance.

The read-only adapter selects the six coordinate records, root metadata and the two raw records for the selected 48-hour block. Capture time is the latest receipt among those nine parents. `parentReceipts` and the minimum `expires` are returned for timestamp presentation. The original derived snapshots remain immutable. Corrupt, missing or expired parents yield unavailable. Lookup addresses the one derived key directly and scans only the small, source-specific raw catalogue.
