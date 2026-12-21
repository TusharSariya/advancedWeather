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

For one station lookup let I be inventory bytes, Z compressed station bytes, U decoded bytes, and P retained profile bytes. A cold lookup requires roughly two transfers, I+Z bytes, plus decompression of U and a full-file scan where the client filters locally. Thirty daily cold lookups imply up to 60 requests and 30(I+Z) transferred bytes. Seven daily retained snapshots require up to 7Z plus metadata, or 7P for extracted results where permitted. A warm immutable cache avoids repeated transfer but may be stale. Record cache identity and age.

Prices in USD as of the check date remain unknown for hosting, egress and storage. No priced tier or trial credit was established for the documented public distribution. Client software has no documented usage charge. Cost is requests × request price + transferred GiB × egress price + retained GiB-month × storage price + compute. No hard dollar bound is possible without object size and hosting terms. Stop before live reads until these are bounded. Registered, paid and self-hosted distribution alternatives were not established. Archive payload rights require review before public redistribution.

## Mapping and proof

Map station and edition to provider/product identity, profile date and level elapsed time to observation validity, native flags to quality, and geopotential height to an explicit vertical convention. Keep pressure units and level type. Issue/publication may be missing or unknown. Actual receipt is adapter-generated evidence. Never derive revision order from a file modification time alone. Model run/member are inapplicable to observations. #16 needs a separate observation role and revision policy. A later sounding can label or contextualise a later outcome but cannot influence the original decision.

[fixture.json](fixture.json) contains invented normalised records. The -9999 marker is a fixture convention, not a newly verified provider code. [proof.py](proof.py) checks 900 hPa, launch and geopotential-height retention, missing humidity, later launch, late revision, unknown receipt, and outage/quota fallback.

Run `python3 -B docs/experiments/source-igra/proof.py`. Expected and observed output is PASS. #23 and #31 receive a conditional SDK choice and unresolved native flags, current station coverage, archive rights, receipt history and SDK integration checks. Synthetic success establishes no measured seeing or fog skill.

## Native interfaces

The [file distribution folder](download/README.md) adds inventory and station ZIP OpenAPI operations, operation-bound synthetic examples and an opt-in Siphon recipe. Root proof also checks ZIP decoding and rejects corrupt data. Native column parsing, inventory rows and monthly/derived products remain explicit integration gaps. The archive placeholders describe envelope shape only.
