# SWPC bulletin access comparison

Checked 2026-12-21 UTC for #79, parent #50, handoff #28. Public documentation and synthetic examples only. SDK execution and provider payloads were not tested.

Use the provider's text bulletin as the baseline, retaining exact bytes and receipt time. A matching archived bulletin received before the decision is a possible fallback. A general outlook cannot establish local aurora visibility.

## Routes and fields

[Three-day product documentation](https://www.swpc.noaa.gov/products/3-day-forecast) links the text delivery and archive. The request specification is an anonymous GET of services.swpc.noaa.gov/text/3-day-forecast.txt. Preserve issue header, dated columns, UT interval labels, forecast Kp and explanatory text. This is a text table with strings, numeric indices and forecast intervals. Exact current header grammar and missing-value markers remain unverified. There is no pagination for one bulletin. A truncated or changed header must fail parsing.

[27-day documentation](https://www.swpc.noaa.gov/products/27-day-outlook-107-cm-radio-flux-and-geomagnetic-indices) describes the longer outlook. [Subscription documentation](https://www.spaceweather.gov/content/subscription-services) identifies weekly issuance with daily radio flux, planetary A and largest planetary K forecasts. Its delivery candidate is text/27-day-outlook.txt on the same host. Keep daily maxima distinct from three-hour Kp. The radio-flux unit and exact native numeric schema require verification. Neither bulletin supplies ensemble members or site coordinates.

[NCEI archive documentation](https://www.ncei.noaa.gov/products/space-weather/partners/swpc-products-and-data) provides dated historical products and currently warns of cloud-migration access delays. It distinguishes the three-day geomagnetic forecast beginning November 2022 from other reports. Product equivalence, gaps and revision retention must be checked before matching an archive to a live bulletin. Directory timestamps and HTML freshness cannot establish issue or receipt time. No complete JSON equivalent or independent mirror was verified. The product documentation specifies three-day issuance at 0030 and 1230 UTC. Delivery latency remains unknown.

## Client assessment

All links checked on the date above. Provider product documentation contains no verified packaged bulletin SDK or OpenAPI specification. Searches for SWPC forecast clients found the following candidates.

| Client | Evidence | Decision |
|---|---|---|
| JimFlannery space_weather_data_mcp, Python | [Repository](https://github.com/JimFlannery/space_weather_data_mcp) documents get_forecast, combining several forecast texts. Exact release, licence and maintenance commitment unverified | Retrieval candidate, but concatenation may lose individual receipt and identity. Do not adopt until preservation and errors are tested |
| st-bender pyspaceweather, Python | [Repository](https://github.com/st-bender/pyspaceweather) documents CelesTrak, GFZ and OMNI index access. Version/licence not established here | No verified SWPC bulletin support. An index client cannot replace these forecasts |
| Python urllib.request and local text reader | [Current Python docs](https://docs.python.org/3/library/urllib.request.html), Python core maintenance, [PSF licence](https://docs.python.org/3/license.html) | Generic retrieval only. Standard library has no package fee, no product parser |
| NCEI archived file | Local Python pathlib reader | Decoder only. Retrieval client and file naming compatibility need validation |

Prefer the community retrieval client if it can retain each original text, timestamp and transport error. Until that is established, generic HTTP with a bounded text read is the simplest conditional route. Pseudocode for future authorized integration is urlopen(documented_url, timeout=10), read a bounded complete response, preserve bytes and headers, validate issue and every table date, then record receipt. On HTTP error, quota, timeout or parse failure use an eligible cached edition or abstain. No library was installed or called remotely.

## Costs and rights

Anonymous product pages establish a public route. No recurring fee, trial credit, billing-account requirement, quota reset, rate ceiling or paid tier was verified. Subscription registration is separate from direct downloads. Self-hosting still incurs runtime and storage costs. Exact retention and redistribution terms require verification before storing provider payloads publicly.

For two bulletins per lookup, let their byte lengths be B3 and B27. One lookup makes two requests and transfers at least B3+B27 bytes plus protocol overhead. Thirty daily lookups make 60 requests and transfer 30(B3+B27). Seven-day retained raw payloads occupy 7(B3+B27), plus metadata. Parsing is linear in bytes. Archive lookup adds listing/index requests of unknown size. Downloading a whole archive is outside this workload. USD total on 2026-12-21 is an unevaluated formula of requests, hosting, egress and storage prices. Unknown provider limits preclude a cost guarantee. Over-quota behavior must stop or use a matching cache. Local synthetic proof has zero network cost.

## Mapping and evidence

Map provider NOAA SWPC, product and bulletin identifier to source identity. Preserve issuance as issued, table periods as valid half-open UTC intervals, and actual successful receipt separately. Publication is unknown unless evidenced. Checksums can identify exact retained bytes but cannot order revisions. Model member, grid and station are inapplicable. Unit, quality and native source text must accompany each value. #16 needs explicit support for outlooks and missing revision order. A later archive download cannot prove that our system possessed it earlier.

Run `python3 -B docs/experiments/source-swpc-text/proof.py`. The invented three-hour interval crosses midnight from 23:00 to 02:00 UTC. It tests date preservation without asserting native bin alignment. The proof rejects a malformed header, a daily outlook used as a local alert, missing receipt and a late correction, and tests cache fallback on unavailable and quota cases. Expected and observed result is PASS. #28 must verify actual bulletin grammar, units, SDK behavior and rights before operational use. [Fixture](fixture.json) and [route matrix](routes.csv) preserve remaining limits.

## Service contract

| Route | Native contract | Coverage |
|---|---|---|
| Three-day and 27-day text | [Bulletin service](bulletins/README.md) | Two GET file operations, text examples and offline recipes |
| NCEI discovery | Product archive links above | Exact edition path and parity unverified, no fabricated operation |

The original replay proof remains the acceptance baseline. Shared OpenAPI validation supplements its semantic checks.

## Availability review

Keep both bulletins for their distinct regional and advance-planning purposes. Use NCEI only for historical edition study. The [availability review](availability.md) distinguishes forward horizons, issuance, unknown delivery lag and historical forecast coverage. The [route dispositions](dispositions.csv) preserve the original route matrix. The extended proof exercises synthetic target containment and receipt cutoffs.
