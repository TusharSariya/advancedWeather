# Retained WeatherNext 3 member coverage (#698)

The offline replay on December 23, 2026 UTC reproduced all 3,072 native-to-explorer comparisons and found 64 complete paired member paths across the three retained hours. The inventory uses the later [native capture](../../m4/wn3/README.md#native-member-extraction), the [explorer projection](../../m4/wn3-display/README.md) and the [extended timeline](../../map-first-review/prototype/range_cache.md).

## Run and observation window

| Evidence | Result |
|---|---|
| Run and native grid | Initialized December 22 at 00:00 UTC, canonical `res_0p1` surface grid at 0.1° |
| Native IDs and coordinates | Ordered IDs 0–63. Zero-based lead positions 24–26 correspond to leads +25, +26 and +27 hours |
| Provider dissemination target | December 22 at 07:45 UTC for GCS ensemble and statistics, 08:10 UTC for BigQuery and Earth Engine statistics |
| Retained readiness metadata | `is_processed=1`, `max_lead_hours=360`. The successful group sentinel records creation at December 22 07:14:54.270 UTC, about 30 minutes before the GCS target |
| Actual provider release | Unknown. The published target and retained sentinel timestamp describe schedule and readiness evidence respectively |
| Complete local native receipt | December 22 18:21:24.078023 UTC, maximum receipt of the 25 parents used by extraction |
| Explorer projection stored | December 22 18:34:38.020216 UTC, with original native receipt carried in its payload |
| Earliest expiry | December 29 18:19:40.289552 UTC, inherited by the projection |
| Valid UTC | December 23 01:00, 02:00 and 03:00 |
| Valid `America/St_Johns` | December 22 21:30, 22:30 and 23:30 NST |

Google describes the listed dissemination times as targets with typical variability of ±15 minutes and occasional deviations of an hour or more. Resolution groups have their own readiness markers. The observed readiness metadata declares a 360-hour run horizon. Local member coverage is limited to three selected leads. [WeatherNext dissemination schedule, updated December 21, 2026](https://developers.google.com/weathernext/guides/dissemination)

All 32 native catalogue records were readable and passed local integrity and retention checks. Extraction used 25 records comprising one consolidated metadata record, seven coordinate or readiness arrays, one sentinel, eight shard indexes and eight matching payload ranges. The native decoder verifies generation alignment for every index and payload pair. The [redacted trace](retained-trace.json) identifies parents by role and SHA-256 prefix and records explorer revision prefix `2ad75ae05290`. The replay compares the full parent digests in memory. Forecast values, full digests and provider object keys stay in the private cache.

| Public town | Native cell centre (degrees north, degrees east) | Native chunk row, column | Explorer cell index |
|---|---|---|---:|
| St. John's | 47.6, −52.7 | 26, 13 | 252 |
| Whitbourne | 47.4, −53.6 | 24, 4 | 295 |

## Coverage by field, town and hour

Each cell shows finite member IDs as **present / expected** for December 23 UTC. The same 64 IDs appear at both towns at each hour. Matching is by ID across towns, hours and fields.

| Native field | Native units | St. John's 01 | St. John's 02 | St. John's 03 | Whitbourne 01 | Whitbourne 02 | Whitbourne 03 |
|---|---|---:|---:|---:|---:|---:|---:|
| `total_cloud_cover` | 1 (fraction) | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 |
| `low_cloud_cover` | 1 (fraction) | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 |
| `medium_cloud_cover` | 1 (fraction) | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 |
| `high_cloud_cover` | 1 (fraction) | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 |
| `temperature_2m` | K | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 |
| `dewpoint_temperature_2m` | K | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 |
| `u_component_of_wind_10m` | `m s**-1` | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 |
| `v_component_of_wind_10m` | `m s**-1` | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 | 64/64 |

- **Town samples.** 64 IDs × 3 hours × 2 towns × 8 fields gives 3,072 expected, 3,072 compared and 3,072 finite matches. No records in this set were unavailable. The explorer reports cloud as percent, temperatures in Celsius and wind components in metres per second.
- **Paired paths.** A full path requires all 48 samples for a single member ID. All 64 expected IDs were present and all 64 paired paths were complete.
- **Masks outside towns.** For every field and hour the 546-cell projection retains 105 masked cells per member (6,720 masks across 64 members), covering the five western columns outside the native chunk. Both town cells are within the retained chunk.
- **Summary-only exclusion.** At December 23 00:00 UTC the retained Earth Engine mean is available for all eight fields. The member explorer returns unavailable for all eight fields and the paired path count for that hour is zero.
- **Decision cutoff replay.** A hypothetical decision one microsecond before complete native receipt excludes the last parent and yields zero eligible paired paths. At complete receipt the same read-only extraction recovers all 64. These cutoffs replay retained records. The separately stored explorer projection first exists at its own later receipt.
- **Extended timeline.** The replay counts 363 cache-qualified UTC instants per timeline mean field within December 21 22:00 through January 6 00:00. The indexed candidates contributing there include December 20 18 UTC, December 21 18 UTC and December 22 00 UTC initializations. These timeline means contribute zero additional member paths.

## Offline verification

From the repository root, use the existing local Python environment with NumPy, numcodecs and Blosc2 available. The wrapper runs the existing `m4.wn3.check_native` module through the repository's read-only SQLite reader after verifying retention. The unwrapped module uses the write-capable cache constructor.

```sh
PYTHONPATH=poc/map/server python -B docs/experiments/wn3-trajectories/inventory/replay.py --native-check
PYTHONPATH=poc/map/server python -B -m m4.wn3-display.check
PYTHONPATH=poc/map/server python -B docs/experiments/wn3-trajectories/inventory/replay.py | cmp - docs/experiments/wn3-trajectories/inventory/retained-trace.json
```

Expected and observed results were a native checker pass (including independent Blosc2 decompression), 3,072 matching explorer comparisons over three actual local views and a byte-identical redacted trace. The existing checkers' corruption, missing member, wrong generation and mask mutations are in-memory simulations. The town counts, summary-only availability, source metadata and timeline coverage come from retained records. Provider requests, response bytes and spend were zero. The replay requires unexpired retained records and will fail once required evidence expires or becomes unavailable.

M5.1.2 and M5.1.3 can join the three leads by UTC, using the town indices, run, revision and strict member pairing above. Additional member hours or fields, actual provider release, repeated-run readiness, out-of-sample forecast skill and field validation remain open. No expanded capture is needed for the three-hour handoff.
