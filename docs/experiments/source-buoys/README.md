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

## Time and #16 mapping

Map provider/platform and station identifiers explicitly. Observation time is validity; first complete retrieval is adapter-generated receipt. Publication and issue are unknown unless evidenced. HTTP metadata alone does not order revisions. Source version, rights, checksum and retention must accompany snapshots. Run/member are inapplicable for this observation source. Missing sea temperature stays unknown. Keep measured position with its timestamp and distinguish a mooring coordinate from an observed drift position. Units, sensor height/depth, averaging window and QC belong beside each quantity.

#16 needs an observation-specific policy and a representation for moving geometry and sensor depth. Historical exports can label outcomes but cannot establish what was available at departure. A later corrected measurement cannot enter an earlier decision.

## Offline checks

Run `python3 -B docs/experiments/source-buoys/proof.py`. The fixture is invented. Expected and actual checks preserve 4 °C sea and 6 °C air, reject stale position or absent sea temperature, exclude late and unknown receipts, accept boundary equality and abstain when compatible fallback evidence is absent. The one-hour position age is a fixture assumption awaiting a scientifically justified threshold. CSV and relative links checked. #23 must verify real station coverage, instruments, licences and SDK parity before operational use.

## Availability extension

[Availability review](availability.md) recommends keeping buoy context while deferring automated contrasts until winter coverage and native fields are verified. [Route dispositions](dispositions.csv) preserve all four existing route identities. The extended proof tests station identity, observation age and route recommendation integrity alongside the original receipt and position checks.
