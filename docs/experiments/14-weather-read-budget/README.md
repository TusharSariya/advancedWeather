# WeatherNext regional read budget

Issue #14, parent #1, handoff to #15. Documentation audit: 2026-12-21 UTC. This is a proposed budget with synthetic sizing, not a measurement, authorization, reader or forecast-skill result. No cloud objects or metadata were read. Existing [#51 evidence](../source-wn3/README.md) and [native format notes](../source-wn3/cloud-storage/formats.md) were reviewed.

## Extract and evidence

Use `gs://weathernext_3_0_0_ensembles/zarr/predictions.zarr`, `res_0p1`, one init and all 64 identifiable samples. [Field manifest](fields.csv) includes four cloud layers, temperature, dew point and vector wind; speed is derived locally. Optional pressure-level wind/temperature/humidity in `res_0p25` are excluded and require their own manifest and budget (including level chunks). Station `res_0p05` does not improve cloud resolution.

Primary documentation checked on the audit date: [variables](https://developers.google.com/weathernext/guides/models), [canonical layout](https://developers.google.com/weathernext/guides/gcs), [schedule](https://developers.google.com/weathernext/guides/dissemination), [pricing](https://cloud.google.com/storage/pricing). The layout documents surface axes `init_time,sample,lead_time,lat,lon`, chunks `1,64,3,45,45` and shards `1,64,24,405,360`. Readiness must be checked separately from scheduled delivery. The 360-hour case requires a synoptic initialization; interim runs cannot supply it. These are documentation claims, not verified object observations.

Synthetic grid origin is latitude -90 and longitude 0, step 0.1 degrees. Nearest indices for St. John's (47.56,-52.71) are (1376,3073), Whitbourne (47.42,-53.55) (1374,3064). Both fall in tile (30,68). The inclusive box 46.5–49.5 N, 55.5–52.5 W maps to rows 1365..1395 and columns 3045..3075: four spatial tiles, rows 30/31 crossed with columns 67/68, sharing an outer shard. Preserve requested and selected coordinates separately. Synthetic mapping must be replaced with actual coordinate arrays before use.

Hand count per fixed variable/init/member/lead-chunk combination: (0,0) and (44,44) occupy one 45×45 tile; moving to (44,45) occupies two. The geographic edge example (1376,3059)/(1376,3060) also crosses one tile edge. For eight fields and three aligned hourly positions, those counts become 8 and 16 inner chunks. The [calculator](calculator.py) deduplicates tiles and shards explicitly.

Windows contain 3, 24 or 360 hourly array positions starting at index 0, excluding the upper endpoint. Actual lead labels and offsets remain unverified. A window starting off the 3-hour boundary can add a lead chunk; crossing a 24-hour boundary adds an outer shard. #15 must enumerate actual selected indices, never use duration alone. Keep the same valid UTC window for home and away, including setup/return constraints; display America/St_Johns. Retain release, actual availability and valid times independently.

An upstream margin is speed × look-back time, not forecast horizon. Illustrative 20 m/s × 3 h = 216 km: about 1.95 degrees latitude and 2.91 degrees longitude at 48 N. Expand upwind using direction, or conservatively all directions if unknown; recompute tiles after expansion. Surface wind is only a proxy for cloud transport, and 360 hours of advection is not a justified margin. A margin can cross both inner and outer edges; the box is not guaranteed adequate. No extra upper-air reads are implicitly permitted.

## Worksheet assumptions and totals

Run from repository root:

```sh
python3 -B docs/experiments/14-weather-read-budget/calculator.py
python3 -B docs/experiments/14-weather-read-budget/checks.py
```

[Scenario table](scenarios.csv) contains 24 rows: point, towns, box and edge, each with 3/24/360 hours and cold/warm totals, all 64 members and eight fields. `objects` counts unique data shards (metadata adds one separate object cold). `chunks` counts unique encoded ranges. One index range per shard and one data range per chunk are assumed, without coalescing. All cold requests, including metadata and indexes, allow one complete retry; totals already multiply by two. No listing, HEAD, polling or hidden client reads are included: requiring any invalidates this plan and requires rebudgeting.

Each numeric inner chunk is synthetically float32: 1,555,200 decoded bytes. The encoded bound of 2,000,000 bytes per chunk, 10,000 per index and 100,000 metadata bytes are arbitrary test caps, not compression measurements or safe production bounds. Compression may expand data. `decoded_bytes` counts full decoded chunk work once; retries are assumed rejected before decode. `peak_numeric_bytes` assumes serial decode plus retained selected output. Actual RSS also includes compressed buffers, codec workspace, indexes, Python/xarray overhead and concurrency, all unknown. A decoder that materializes entire outer shards would require 895,795,200 numeric bytes per field/shard and invalidates the serial-inner-chunk estimate.

Warm means an exact repeat with metadata, indexes and decoded chunks pinned to the same object generations and held locally: zero additional requests/transfer/retries. The decoded column remains logical array size, not new decode work. Cache loss, changed generations, new init, partial hits or required freshness checks require charging misses as cold. Never assume an hourly refresh is warm.

## Proposed ceilings and pricing

Start with two towns and 3 hours. A proposed per-run guard is 64 MiB transfer, 100 requests and USD 0.10; four fresh runs daily for 30 days give 120 cold runs, at most 7.5 GiB, 12,000 requests and USD 12. Retain selected numeric output locally seven days: two sites × 3 hours × 64 × 8 × 4 = 12,288 bytes/run; 28 runs = 344,064 bytes, excluding provenance/encoding. Cache one run locally; do not retain full remote arrays. All ceilings are proposals, not spending authority.

Pricing context: USD, documentation date 2026-12-21, canonical Standard storage, proposed compute in us-east1 (guide recommendation); local Newfoundland downloads have a different network path. Actual source location, billing SKU, destination, tax, discounts and compression bounds remain unconfirmed. Do not substitute displayed default-region rates. Let A/B be applicable Class A/B USD/request, E and R network/retrieval USD/GiB, S retained USD/GiB-month and C compute USD/run. Then total is `NA*A + NB*B + transfer/2**30*(E+R) + retained_GiB_month*S + C`. Classify all actual calls before use. No free tier is assumed. Local retention has no cloud storage charge only if no upload occurs. All unknown applicable rates or sizes mean unknown cost, not zero.

## Exact preflight handoff

The executable `preflight` gate is tested with a fake callback. #15 must first require owner authorization, matching region/currency/date, generation-pinned metadata, verified codecs/dtypes/coordinates, readiness and complete 64-member horizon. Then:

```text
Enumerate unique metadata, index and payload requests from actual selected indices.
Require finite nonnegative bounds for every request, retry, transfer and cost term.
Reserve worst-case totals including every permitted retry from run and monthly budgets.
Reject unknown totals or any total greater than its remaining configured limit.
Only after successful reservation may the first network call occur.
Debit actual usage, retain reservations for in-flight calls, stop on unexpected calls,
range fallback/full-object responses, changed generations or exhausted retry allowance.
Release unused reservation only when completion or cancellation is accounted for.
```

Metadata discovery is itself billable: absent retained verified metadata, a separately authorized bounded discovery phase is needed. The checker demonstrates 101 bytes against a 100-byte limit makes zero callback calls, plus unknown, NaN, negative, request and dollar failures; exact equality succeeds. It also checks hand counts, retries, CSV structure and relative links.

Missing compressed/index sizes, client request amplification, dtype and peak RSS could change the recommendation. A later separately authorized pilot should cap one metadata discovery phase, then one pinned shard index and at most one chunk for one field, with request/byte/USD ceilings fixed before each phase. Record encoded sizes, range behavior, actual calls, generation and peak RSS; refuse any full-object fallback. Such a pilot measures transport only, not regional forecast quality. No real-world validation is complete here; #15 must not activate this synthetic budget as a production allowance.
