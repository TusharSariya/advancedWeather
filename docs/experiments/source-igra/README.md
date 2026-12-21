# IGRA access comparison

Checked 2026-12-21 UTC for #66, parent #50, consumers #23 and #31. Public documentation and synthetic checks only. No provider data requests, installations or spending.

Keep IGRA for historical profile context and defer live departure use pending coverage and latency evidence. See the [availability review](availability.md) and [route dispositions](dispositions.csv).

Prefer Siphon's IGRA client after testing metadata retention and current endpoint compatibility. Retain the native archive alongside parsed levels. Use an already archived compatible sounding on service failure, otherwise abstain. A station's presence in the catalogue does not establish a useful sounding near Newfoundland tonight.

## Routes

The [NCEI product page](https://www.ncei.noaa.gov/products/weather-balloon/integrated-global-radiosonde-archive) identifies IGRA 2.2 and plain text distribution over HTTPS and legacy FTP. Inventory records provide station IDs, location and coverage. Individual station files contain either recent years or the full record. Monthly means and derived parameters answer different questions. Migration warnings make current delivery latency uncertain. No fee, token or billing prerequisite is specified on this page. Quotas, service guarantees and redistribution terms remain unverified.

| Route | Shape and use | Failure |
|---|---|---|
| Station inventory | Station ID, location, coverage and metadata | Current position may miss historical station moves |
| Recent station file | Multiple soundings and levels in one station file | No guarantee of a launch before the cutoff |
| Full station archive | Compressed plain-text history, locally selected times | A small time selection may still transfer the whole station |
| Monthly/derived products | Aggregates or derived diagnostics | Cannot replace a particular raw sounding |
| Preserved local file | Original bytes plus receipt and identity | Missing receipt cannot establish operational availability |

The [Siphon implementation](https://unidata.github.io/siphon/latest/_modules/siphon/simplewebservice/igra2.html) uses the full-record directory and returns body and header frames. Its fixed-width parsing and cleanup need validation against IGRA 2.2 before adoption. Record pressure, level type, geopotential height, temperature, humidity, wind, elapsed time and all quality markers. Native sentinel values and scales must come from the current format specification. This study has not verified every column width or flag code. No numeric default is permitted for an unresolved field. Reject truncated archives and partial profiles required by the consumer.

## SDK matrix

| Client | Evidence checked today | Choice |
|---|---|---|
| Python Siphon, Unidata/Siphon Developers | [API](https://unidata.github.io/siphon/latest/api/simplewebservice.html), [repository](https://github.com/Unidata/siphon), [registry](https://pypi.org/project/siphon/). Registry shows a July 2026 release and BSD-3-Clause licence | Retrieves and decodes IGRA. Best candidate, subject to field parity and endpoint validation |
| Python igra, MBlaschek | [Repository](https://github.com/MBlaschek/igra) documents station list retrieval, download and local xarray reading | Useful alternative. Exact current release and licence not confirmed. Default pressure-level processing can alter the vertical sample, so require table mode and preserve interpolation flags |
| Generic HTTPS/FTP tools | NCEI documents both transports | Fallback transport only. No specialised provider SDK established by the product page |
| Local JSON fixture | Python standard library | Offline proof only, no network terms |

Documented future trace, not executed, is `IGRAUpperAir.request_data(time, site_id, derived=False)`, using an evidenced 11-character station ID. Inspect both returned frames, native level flags, launch metadata and missing values before accepting the result. Preserve response identity and complete receipt outside the client. A date filter does not prove a bounded network transfer. No SDK was installed. Provider documentation and the two client projects were searched. No generated provider client was verified. Siphon supports retrieval, while a local xarray reader alone cannot acquire the source.

## Dry cost and access

The route comparison below was checked on 2026-12-21 against the [NCEI product description](https://www.ncei.noaa.gov/products/weather-balloon/integrated-global-radiosonde-archive) and [Siphon retrieval implementation](https://unidata.github.io/siphon/latest/_modules/siphon/simplewebservice/igra2.html). Only documentation was read. Payload sizes and actual runtime remain unmeasured. The implementation selects dates after downloading the station ZIP, so a single profile selection does not bound transfer to that profile.

For this dry estimate, one lookup means one selected file or one station, once per day. Use HTTPS and assume successful GETs, no retries, no HEAD calls and no conditional requests. File identities are already known except for the explicitly counted inventory lookup. Each symbol is bytes for one daily edition, assumed constant solely for comparison. Real totals sum the actual daily sizes. `I` is inventory size. `R`, `F` and `D` are recent, full-history and derived station ZIP sizes. `M` is one monthly variable/time file. `U_X` is the decoded size of file `X`. `P_X` is the selected local output, which can be much smaller than the transfer. No numeric size is inferred from these symbols.

| Route | One lookup requests and bytes returned | 30 daily lookups requests and bytes returned | Client bytes read and compute per lookup | Seven-day rolling retention at steady state |
|---|---|---|---|---|
| Inventory | 1 GET, `I` | 30 GETs, `30I` | Scan `I`, extract station rows | `7I` |
| Recent station | 2 GETs, `I+R` | 60 GETs, `30(I+R)` | Read inventory and ZIP, inflate and scan `U_R`, select `P_R` | `7(I+R)` native bytes |
| Full station | 2 GETs, `I+F` | 60 GETs, `30(I+F)` | Read inventory and ZIP, inflate and scan `U_F`, select `P_F` | `7(I+F)` native bytes |
| Monthly means, one variable and UTC sampling time | 1 GET, `M` | 30 GETs, `30M` | Scan `U_M` after decoding if compressed, select `P_M` | `7M` native bytes |
| Derived station parameters | 2 GETs, `I+D` | 60 GETs, `30(I+D)` | Read inventory and ZIP, inflate and scan `U_D`, select `P_D` | `7(I+D)` native bytes |
| Local synthetic fixture | 0 network requests, 0 network bytes | 0 network requests, 0 network bytes | Read local `fixture.json` and generated ZIP, run standard-library checks | One versioned fixture and code, unchanged daily |

Monthly means and derived parameters share a route key in [routes.csv](routes.csv), but have separate cost rows because their file organization differs. For multiple monthly variables/times, sum the requested file sizes and counts. The current-month and full-history monthly choices each use their own `M`. A cold station lookup includes inventory each time to make its assumptions visible. Reusing one verified inventory across the month reduces station totals to 31 GETs and `I+30X`, where `X` is `R`, `F` or `D`. Sharing one station profile between the two illustrative sites requires a representativeness decision and does not double network reads. Cache reuse must retain identity, receipt and age.

Provider storage bytes read are unknown for every external route. HTTPS response length measures returned bytes, not provider disk I/O. Client disk reads include compressed input and decoded content where materialized. Memory and CPU depend on `U_X`, parser behavior and selection size. Seven snapshots retained as native bytes use the amounts above plus manifests, inventory metadata and checksums. Retaining derived outputs adds up to `7P_X` and does not replace provenance. During a 30-day month starting empty, seven-day retention with one edition per day produces 189 edition-days of storage, or `6.3` editions-month using a 30-day billing month. At steady state the conservative storage bound is seven editions-month. These are sizing formulas, not measurements. Unchanged editions may deduplicate, but no saving is assumed.

| Route | Access and fee evidence on 2026-12-21 | Quota scope, reset and overage | Cost treatment |
|---|---|---|---|
| Inventory | Public documented file distribution, no token, billing prerequisite or tariff specified | Numeric request/rate limits and reset period unknown, no automatic paid overage established | Provider charge unknown, local transfer/storage/scan rates unknown |
| Recent station | Same public distribution, no registered or paid tier established | Rate/volume entitlement and overage policy unknown | Size `R` and decode cost unknown |
| Full station | Same public distribution, no registered or paid tier established | Rate/volume entitlement and overage policy unknown | Size `F` and full-file scan cost unknown |
| Monthly means | Same public distribution, no distinct tariff established | Product-specific quota and overage unknown | Size depends on variable/time and current-month versus history choice |
| Derived parameters | Same public distribution, no distinct tariff established | Product-specific quota and overage unknown | Size `D` and parsing cost unknown |
| Local synthetic fixture | [Synthetic specification](fixture.json), local Python execution | Network quotas, billing eligibility, reset and overage inapplicable | Zero network spend, local compute/storage uses existing resources |

For each external row, estimate USD cost as request count × USD/request + returned bytes / 2^30 × USD/GiB transfer + retained GiB-month × USD/GiB-month + compute seconds × USD/second. Every rate and actual runtime is unknown as of 2026-12-21. User-hosted egress or storage charges depend on the selected environment. Public access alone supplies no dollar guarantee. No trial, registered-free quota, paid tier or self-hosted distribution service was established. New hosting would require its own estimate. On throttling or outage, stop requests and use only an eligible retained profile, otherwise abstain as the existing proof checks. Do not assume payment buys capacity. Storage and redistribution rights remain unresolved and require review before retaining or publishing provider payloads.

Verification after this documentation repair reproduced all three existing PASS groups, including pressure and missing-humidity handling, late receipt and launch exclusion, eligible-cache fallback, corrupt ZIP rejection and default network refusal. Relative links, CSV structure and whitespace checks passed. No source contract or fixture behavior changed.

## Mapping and proof

Map station and edition to provider/product identity, profile date and level elapsed time to observation validity, native flags to quality, and geopotential height to an explicit vertical convention. Keep pressure units and level type. Issue/publication may be missing or unknown. Actual receipt is adapter-generated evidence. Never derive revision order from a file modification time alone. Model run/member are inapplicable to observations. #16 needs a separate observation role and revision policy. A later sounding can label or contextualise a later outcome but cannot influence the original decision.

[fixture.json](fixture.json) contains invented normalised records. The -9999 marker is a fixture convention, not a newly verified provider code. [proof.py](proof.py) checks 900 hPa, launch and geopotential-height retention, missing humidity, later launch, late revision, unknown receipt, and outage/quota fallback.

Run `python3 -B docs/experiments/source-igra/proof.py`. Expected and observed output is PASS. #23 and #31 receive a conditional SDK choice and unresolved native flags, current station coverage, archive rights, receipt history and SDK integration checks. Synthetic success establishes no measured seeing or fog skill.

## Native interfaces

The [file distribution folder](download/README.md) adds inventory and station ZIP OpenAPI operations, operation-bound synthetic examples and an opt-in Siphon recipe. Root proof also checks ZIP decoding and rejects corrupt data. Native column parsing, inventory rows and monthly/derived products remain explicit integration gaps. The archive placeholders describe envelope shape only.
