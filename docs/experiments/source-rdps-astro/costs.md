# Comparable dry workload

Checked 2026-12-21 UTC. These are algebraic estimates for one daily lookup, two fields and both sites in the same downloaded domain. No payload sizes, timings or monetary rates were measured. The [product documentation](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_rdps/readme_astro-rdps-datamart-alpha_en.md) was rechecked and supports separate field files and HTTPS or AMQP discovery. Rendered documentation failed to open, so its source was used.

Let B be one compressed field file's bytes, H directory bytes, N daily AMQP notification bytes including protocol overhead, P the page and all K assets' total bytes, J the retained local fixture bytes, and R receipt metadata per lookup. Unequal field sizes replace 2B with their sum. All sizes remain unknown until separately authorized measurement. Provider internal bytes read are unknown for every remote route. Returned bytes below describe full downloads without range reads or retries.

| Route | One lookup requests and returned bytes | 30 days requests and returned bytes | Client bytes read and compute per lookup | Seven-day retained bytes |
|---|---|---|---|---|
| HTTPS GRIB2 | 1 listing + 2 GET, H+2B | 90 GET, 30H+60B | 2B to decode, two decodes and two-site extraction, time and peak memory unknown | 14B+7R, listing discarded |
| AMQP plus HTTPS files | Persistent connection, message count unknown, 2 GET, N+2B | Connection/reconnect count unknown, 60 GET, 30N+60B | 2B to decode, two decodes plus connection handling, resources unknown | 14B+7R, notifications discarded after provenance extraction |
| Astronomy page | 1+K GET, P | 30(1+K) GET, 30P | P browser input, rendering CPU/memory unknown, no numerical extraction assumed | 7P+7R if snapshot retention permitted |
| Local fixture | 0 network requests, 0 network bytes | 0 network requests, 0 network bytes | J local bytes, JSON parsing time/memory unmeasured | J for the unchanged version, 7J only if keeping daily copies |

The [Datamart documentation](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-datamart/readme_en.md), rechecked on this date, identifies DD-Alpha as experimental. Its general Datamart retention statements do not supersede the astronomy guide's 24-hour alpha history. This estimate's seven-day retention is client storage, conditional on applicable rights.

| Route | Authentication, quota and billing treatment | Overage and cost uncertainty |
|---|---|---|
| HTTPS GRIB2 | Public file access documented. No account or billing account established as necessary. Numerical request/byte quota, reset and rate limits unknown from checked guides | No verified per-request tariff or automatic monetary overage. Throttling or unavailable files cause cache selection or abstention. Client bandwidth, decode and storage rates unknown |
| AMQP | Product guide documents notification access. Broker credentials, subscription limits, reset and connection entitlement still unverified | No verified paid tier or overage schedule. Include persistent connection and retrieval costs, abstain on quota rejection |
| Astronomy page | Public browser route. No subscription, billing requirement or paid numerical tier verified. Rate and asset limits unknown | Rendering, bandwidth and storage costs depend on client environment. Stop numerical use because graphics supply only manual context |
| Local fixture | Network authentication, provider quota, reset, billing account, tier and overage all inapplicable | Provider network charge inapplicable. Existing local disk and CPU have unpriced opportunity costs |

For each remote route, a client estimate in CAD would be request count × CAD/request + transferred bytes × CAD/byte + compute seconds × CAD/second + retained byte-months × CAD/byte-month. With seven-day steady retention, retained byte-months equal the retained bytes above for a one-month estimate. Currency is an estimate convention, not a provider quote. As of the audit date every rate remains unknown and the total cannot be represented as zero. No trial allowance, paid tier or numerical quota was established by the checked guides. No new billing claim is inferred. An archive cost-recovery inquiry is separately discussed in [availability](availability.md) and is outside this daily workload.

Synthetic route failures in [proof.py](proof.py) now suppress a deliberately eligible primary record on unavailable or over-quota status. A valid cache is selected with explicit cache provenance. Empty, stale, late, unknown-receipt and incorrect-legend caches cause abstention. These are invented statuses and proposed behavior, with no observed provider error response.
