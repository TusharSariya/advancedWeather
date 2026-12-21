# Marine buoy access comparison

Checked 2026-12-21 UTC for #67, parent #50 and handoff #23. Documentation and synthetic evidence only. No provider requests or measured skill.

Prefer a documented machine observation route once station coverage and sea-temperature semantics are confirmed. OWSLib is a conditional client for a verified GeoMet feature collection. Sarracenia is a candidate for file delivery. Until the collection and fields are established, use the public marine summary for human context and abstain from an automated air/sea contrast.

## Contract coverage

| Route | Contract | Remaining gap |
|---|---|---|
| Marine summary | Human display described below | No verified machine schema |
| GeoMet candidate | Discovery only | Buoy collection and native fields unresolved |
| SWOB files | [Documented download subset](swob-download/README.md) | Native XML envelope and platform selection unresolved |
| Local retained records | [Schema, examples and reader](local-records/README.md) | Synthetic sidecar only |

The follow-up check found the official marine file path and naming convention in the station documentation. [Marine SWOB download contract](swob-download/README.md) covers the verified transfer subset. Payload fields remain unverified. Earlier inaccessible links used an obsolete documentation location.

## Route evidence

[ECCC marine buoy guidance](https://www.canada.ca/en/environment-climate-change/services/general-marine-weather-information/observations/buoy.html) describes buoy observations. The inventory links a marine summary, but a displayed station must not be assumed to supply every quantity. Current station identifiers, mooring position, sensor depths, cadence, latency and archive continuity remain unverified.

The [SWOB-ML user guide](https://dd.weather.gc.ca/today/observations/doc/SWOB-ML_Product_User_Guide_v8.16_e.pdf) includes station identifiers, observation dates, latitude/longitude, air temperature in °C, wind speed and sensor vertical displacement. It includes distinct platform sections. A field's existence in that guide does not establish its presence for a Newfoundland buoy. The sea-temperature label, sensor depth, QC codes and wind averaging/convention require platform-specific confirmation. Retain the source attribute names and units. Do not infer direction from an unexplained numeric code.

The [SWOB route documentation](https://eccc-msc.github.io/open-data/msc-data/obs_swob/readme_swob_en/) and [GeoMet documentation](https://eccc-msc.github.io/open-data/msc-geomet/readme_en/) were inaccessible in this check. Consequently no exact collection, file pattern, endpoint version, pagination contract or archive availability is claimed. Follow discovery links before implementation. A JSON feature response would require properties, geometry and next links; XML requires its namespace and element definitions. These are expected protocol shapes pending product validation. A status page cannot replace raw quality fields.

## Clients and request trace

| Route | Client evidence checked today | Use and limitation |
|---|---|---|
| Feature query candidate | [OWSLib](https://github.com/geopython/OWSLib), GeoPython, Python, BSD-3-Clause, active repository and [0.37.dev0 docs](https://geopython.github.io/OWSLib/) | Standard OGC client. Buoy collection support unverified. Public endpoint authentication and quotas require confirmation |
| Observation file candidate | [Sarracenia](https://github.com/MetPX/sarracenia), MetPX, Python, GPL-2.0, development history and tests visible | Retrieval tool. Broker setup and buoy routing unverified. It does not decode sea-temperature semantics |
| Local XML | Python ElementTree, Python core, PSF licence, [current documentation](https://docs.python.org/3/library/xml.etree.elementtree.html) | Decoder only. Retain attributes and units, reject incomplete documents |
| Summary | Provider browser | Human inspection. No supported machine SDK verified |
| Retained fixture | Python json, same Python licence | Local synthetic reader only |

Provider guidance and the above client repositories were searched. A follow-up found the CIOOS AMQP ingestion client described in the download contract. Its licence, field fidelity and archive behavior still require verification. Exact pinned releases and actual service behavior remain untested. Prefer OWSLib if discovery confirms required fields. Raw transfer is a fallback only if no adequate client is established.

Documented [OWSLib usage](https://owslib.readthedocs.io/en/stable/usage.html) supplies the pattern `Features(service_url)`, then `collections()` and `collection_items(collection_id, ...)`. First discover the collection, then request an explicitly bounded station/time selection. Preserve geometry, native properties, quality and next links through completion before recording receipt. Handle timeout, 429, missing collection and incomplete pages by retaining a compatible cached observation or returning unknown. This pseudocode was not executed.

## Cost and rights

The public informational page is the simplest no-charge viewing baseline. No verified paid tier, trial credit or account quota was found. Public documents do not establish unlimited machine access. Data licence, attribution, storage and redistribution terms must be confirmed for the exact collection and platform before adoption.

For one station lookup assume p pages and b total response bytes, with both unknown until metadata is validated. One lookup uses p requests and b bytes. Thirty daily lookups use 30p and 30b; seven-day retention holds at most 7b before indexing and compression. File delivery may transfer a larger file F, costing F per selected hour even if the useful row is small. Client compute is measured in parse CPU time, currently unknown. Host storage/egress costs equal retained/transferred GB times the selected host rate, currency and rate date unresolved. No vendor-price total is asserted. Stop on unknown billing or quota. Self-hosted clients add runtime costs and cannot manufacture an upstream archive.

## Route cost comparison follow-up, 2026-12-21

This dry worksheet repairs the missing comparison. It assumes one station lookup per day, 30 days and deletion after seven days. Sizes, latency and CPU use are unknown because no provider payload was requested. Symbols describe whole responses, including unused fields. The two observing sites may share one buoy context record, so they do not double the assumed requests. Station selection remains unresolved.

| Route | One lookup requests and bytes returned | Provider bytes read | 30 daily lookups | Seven-day retained bytes | Client compute and network |
|---|---|---|---|---|---|
| Marine summary | `q` browser requests, `H` bytes including required assets, both unknown | Unknown server work and cache behavior | `30q` requests, `30H` bytes | At most `7H` if lawful snapshots retained | Render time `tH` unknown per visit, `30tH` total. Download `H` per visit, no onward transfer assumed |
| GeoMet candidate | `p` completed pages, `B` total bytes, both unknown | Unknown scanned bytes, cannot infer from returned subset | `30p` requests, `30B` bytes | At most `7B` plus metadata | Parse time `tB` unknown, `30tB` total. Download `B` per lookup |
| SWOB marine download | One known-file GET, `F` entire XML bytes unknown | Unknown backend read/cache work, no subset savings established | 30 GETs, `30F` bytes | At most `7F` plus metadata | Parse time `tF` unknown, `30tF` total. Download `F` even for one selected row |
| Local fixture | Zero remote requests, zero returned network bytes. Local file read `L` | Inapplicable | Zero network bytes or requests, `30L` local bytes read | One unchanged fixture of `L` bytes, or `7L` if separately copied daily | Local parse time `tL` unknown, `30tL` total. Network and provider charges inapplicable |

The SWOB row starts with an already discovered object. Directory discovery adds `d` HTTP requests and `D` returned bytes per lookup, making totals `30(1+d)` and `30(F+D)`. Sarracenia instead adds persistent connection, notification traffic and process runtime, all unmeasured. The GeoMet row excludes initial collection discovery, which similarly adds unknown requests and bytes. Retries, error bodies and repeated pages add to every external total. A failed request is never assumed free of transfer. Retained-byte bounds exclude indexes, checksums and logs, which require a separately measured allowance.

| Route or execution tier | Account and provider price evidence | Compute, egress and storage price | Currency and price date | Quota, reset and overage trigger |
|---|---|---|---|---|
| Marine summary public viewing | Existing audit identifies no-charge viewing. No paid tier or trial evidenced. Account requirements for automated reuse unverified | Local browser and connection cost unknown. Hosted capture adds chosen host charges | No quoted tariff. Currency unknown. Evidence reviewed 2026-12-21 | Machine rate limit and reset unknown. Stop on throttling or new billing requirement |
| GeoMet candidate | Exact collection, authentication and billing requirement unverified. No free credit or paid allowance assumed | Client compute and host ingress, onward egress and storage rates unknown | Currency and applicable tariff date unknown, reviewed 2026-12-21 | Quota scope, reset and chargeable overage unknown. Stop before a billing-dependent query |
| SWOB marine download | Prior documented GET has no authentication header. This alone establishes no tariff or unlimited allowance | Downloader/decoder compute and selected host transfer/storage rates unknown | Currency and applicable tariff date unknown, reviewed 2026-12-21 | Request/retry allowance and any overage unknown. Stop on throttling, unknown billing or loss of permissions |
| Self-hosted retrieval for the external routes | Same upstream restrictions apply. No hosting account, plan or free trial selected | Compute plus storage plus transfer billed by chosen host if applicable. Rates unknown | Currency and tariff date depend on host, unknown | Instance/runtime, disk and transfer thresholds depend on host. No hosting authorized here |
| Local fixture | No provider account, billing tier, quota or reset | No marginal provider cost. Existing machine time/disk unpriced, network terms inapplicable | Provider currency and price date inapplicable | Provider overage inapplicable, local disk capacity still finite |

For a selected host, calculate `CPU seconds × CPU rate + GB-months × storage rate + charged transfer GB × transfer rate + request charges`, including any baseline runtime fee. Rates and billing units must be confirmed before converting bytes to charged GB. With constant daily bytes `X`, seven retained daily snapshots and a 30-day month, end-of-day retained volume sums to `X × (1+2+3+4+5+6+7+23×7) = 189X` byte-days, or `6.3X` average bytes over that month. Actual billing granularity and deletion times can change that amount. The peak is `7X`. Provider bytes read remain unknown even if returned bytes are measured. No monetary total can be justified from these unknown inputs.

Documentation rechecks of the [Datamart overview](https://eccc-msc.github.io/open-data/msc-datamart/readme_en/), [GeoMet overview](https://eccc-msc.github.io/open-data/msc-geomet/readme_en/), [FAQ](https://eccc-msc.github.io/open-data/faq/readme_en/) and [marine station guide](https://eccc-msc.github.io/open-data/msc-data/obs_station/readme_obs_insitu_swobdatamart_fr/) were inaccessible through the browsing tool on 2026-12-21. Earlier findings above remain dated evidence. This follow-up establishes no new tariff, quota or retention right. Public viewing does not establish permission to retain and redistribute a particular observation product. Operational use remains deferred pending those terms, winter coverage and native field validation.

Verification on 2026-12-21 reproduced all four offline proof groups, relative links, CSV widths and whitespace checks. This documentation-only cost worksheet changes no selection or fallback behavior.

## Time and #16 mapping

Map provider/platform and station identifiers explicitly. Observation time is validity; first complete retrieval is adapter-generated receipt. Publication and issue are unknown unless evidenced. HTTP metadata alone does not order revisions. Source version, rights, checksum and retention must accompany snapshots. Run/member are inapplicable for this observation source. Missing sea temperature stays unknown. Keep measured position with its timestamp and distinguish a mooring coordinate from an observed drift position. Units, sensor height/depth, averaging window and QC belong beside each quantity.

#16 needs an observation-specific policy and a representation for moving geometry and sensor depth. Historical exports can label outcomes but cannot establish what was available at departure. A later corrected measurement cannot enter an earlier decision.

## Offline checks

Run `python3 -B docs/experiments/source-buoys/proof.py`. The fixture is invented. Expected and actual checks preserve 4 °C sea and 6 °C air, reject stale position or absent sea temperature, exclude late and unknown receipts, accept boundary equality and abstain when compatible fallback evidence is absent. The one-hour position age is a fixture assumption awaiting a scientifically justified threshold. CSV and relative links checked. #23 must verify real station coverage, instruments, licences and SDK parity before operational use.

## Availability extension

[Availability review](availability.md) recommends keeping buoy context while deferring automated contrasts until winter coverage and native fields are verified. [Route dispositions](dispositions.csv) preserve all four existing route identities. The extended proof tests station identity, observation age and route recommendation integrity alongside the original receipt and position checks.
