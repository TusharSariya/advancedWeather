# WorldCover interface research

Checked 2026-12-21 for #86 and #50. Recommendation for #21 is a retained v200 Map tile with Rasterio, explicit epoch and legend. Tree cover is a potential obstruction requiring separate height evidence. No observation of the 2027 example night or measured prediction skill is claimed.

[Download contract](download/README.md), [routes](routes.csv), [synthetic pixel](fixture.json), [sidecar schema](pixel.schema.json) and [offline proof](proof.py) provide the handoff. The scope includes a full-object download contract. Hosted catalogue, processing and display interfaces remain gaps requiring additional native contract research before implementation.

## Evidence and routes

All evidence below was inspected on 2026-12-21.

| Route | Use and interface | Gap |
|---|---|---|
| Public Map objects | Anonymous COG acquisition under v200/2021/map, baseline | Object catalogue and actual MIME not exercised |
| Terrascope | Registered tile download and InputQuality via terracatalogueclient | Search JSON, pagination, authentication lifecycle and download errors unverified |
| Viewer and WMS | Human inspection and rendered RGB | RGB cannot reliably recover the original classes |
| Zenodo and ESA | Versioned archive fallback | Archive selection and compressed bytes not measured |
| Earth Engine | Hosted ESA/WorldCover/v200, Map band | Project access, computation wire contract and billing eligibility need verification |
| Local cache | Repeated static lookup and replay | Only use retained edition with known first receipt |

The [provider access guide](https://esa-worldcover.org/en/data-access) documents 3-degree Map tiles, EPSG:4326, the two editions, quality availability and delivery choices. Its composites have different layouts and must be kept separate. It identifies 2020/v100 and 2021/v200 algorithm changes, so differences cannot be attributed solely to vegetation change. The [catalogue](https://developers.google.com/earth-engine/datasets/catalog/ESA_WorldCover_v200) supplies the eleven-class legend and 10 m nominal scale. Tree cover is code 10. The class lookup in proof.py preserves every catalogue code. A no-data value of zero is a local synthetic assumption until checked against actual raster metadata. Native no-data must come from the GeoTIFF mask and nodata tag. InputQuality is unavailable in the baseline route, so quality stays unknown.

## Native shape and client selection

Native data is a georeferenced raster with integer class values and spatial dimensions. Coordinate input is east-positive longitude then latitude. Read CRS, affine transform, bounds, dimensions, band count, dtype, mask and nodata from the file. Never interpolate categorical codes. Exact dimensions and compressed block layout must be inspected locally. The JSON fixture is a synthetic local sidecar and is never described as a provider JSON response.

| Client | Coverage, maintenance evidence and limitations |
|---|---|
| Rasterio, Python, rasterio project | Preferred local GeoTIFF reader. [Quickstart](https://rasterio.readthedocs.io/en/stable/quickstart.html) currently identifies 1.4.4 and documents open/read/metadata. [Repository](https://github.com/rasterio/rasterio) supplies licensing and release evidence to recheck before adoption. No authentication for local files. Remote acquisition would incur transport and must be separately configured. |
| terracatalogueclient, Python, VITO | Provider guide explicitly recommends this package for registered downloads. [Installation](https://vitobelgium.github.io/terracatalogueclient/installation.html). Current package release, licence, result object fields and error classes remain unverified. |
| Earth Engine Python/JavaScript, Google | Official catalogue demonstrates ImageCollection and Map selection. Client serialization, quotas and account terms need separate verification. No raw HTTP recipe is recommended yet. |
| AWS CLI | Provider documents anonymous object sync. Bulk sync is inappropriate for a point lookup without byte bounds. No cloud operation was performed. |

The [recipe](download/recipes.py) traces a supplied local path through Rasterio.open, index and masked window read. It retains tags and nodata and rejects coordinates outside the tile. Rasterio was not installed or executed in this research. The dependency-free proof tests sidecar interpretation only. Provider guide and Rasterio documentation were searched for client options. No dedicated WorldCover SDK was established beyond the documented catalogue client.

## Cost and operational bounds

Provider data is offered without a data fee and with attribution obligations. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) governs reuse. Preserve dataset citation, edition and attribution with derived outputs. Infrastructure prices, storage charges and account-specific limits remain unknown as of the audit date.

Let B be compressed tile bytes, R the requests needed for one point lookup, C compute per lookup, S storage price per byte-day and E egress price per byte. One uncached lookup reads B, returns one categorical value plus metadata and uses one full-object GET after filename discovery. Thirty uncached daily lookups read 30B with 30 GETs plus discovery. Seven-day retention uses up to 7B and approximately 210B byte-days over 30 days if each daily copy is retained separately. Reusing a single immutable tile needs one download, local daily reads and at most 30B byte-days. Cost is requests times request price plus bytes times E plus byte-days times S plus 30C. All prices/currency remain unknown. No numeric zero-total-cost claim is made.

Terrascope adds registration and potentially catalogue requests. Archive routes replace B with larger archive bytes. Earth Engine adds compute, platform access and export costs whose eligibility, quota/reset period and overage trigger remain unverified. Viewer traffic is not a numeric input route. Local cache has zero provider requests with local resource costs. No remote refresh is required daily for a fixed edition. Stop on unavailable or over-quota service, use eligible cache or abstain. Do not silently substitute v100 for v200 or rendered pixels for classes.

## Time mapping and acceptance

Map edition and epoch to static source identity and coverage. Provider issue time, publication and revision timestamp are unknown unless explicitly evidenced. Record actual first receipt separately using the adapter clock. Source valid forecast time and ensemble member are not applicable. Preserve native spatial reference and categorical unit, site selection and quality unknown. Adapter-generated receipt and identifiers are distinct from provider metadata. No #16 schema changes are proposed.

The synthetic decision is 2027-01-10 00:00 UTC, local Jan 9 20:30, target 02:00 UTC. The two illustrative sites are St. John's and Whitbourne. Fixture checks retain tree legend/epoch, reject using a class as height, flag no-data, exclude 00:10 receipt from the 00:00 decision, preserve unknown publication/receipt, and use same-edition cache or abstain on service failure. Real native payload fidelity, pixel coverage and error response semantics remain unverified.

Run from repository root

```sh
python3 -B docs/experiments/source-worldcover/proof.py
python -B scripts/source_contracts/validate.py docs/experiments/source-worldcover/download
```

Expected and observed results are passing synthetic proof and one operation-bound placeholder example. The sidecar schema additionally validates fixture structure. This research hands #21 a candidate static obstruction input with unresolved quality and native transport details.

## Hosted interface follow-up

The [Earth Engine contract](earth-engine/README.md) now scopes value:compute with WorldCover Map request and response examples, plus an opt-in official SDK recipe. This supersedes the earlier missing-computation-contract entry. Actual serialization, execution and account pricing remain unverified.

The [TerraCatalogue usage guide](https://vitobelgium.github.io/terracatalogueclient/usage.html), inspected 2026-12-21, identifies the service root https://services.terrascope.be/catalogue/ and client documentation version 0.1.19. Catalogue.get_collections returns Collection iterators, get_products requires a collection identifier, and TooManyResultsException indicates query pagination limits. The provider WorldCover page recommends this client but a concrete WorldCover collection identifier and full native wire response were not established from these pages. Catalogue discovery therefore remains a documented client route with an explicit contract gap. Do not invent a collection identifier or assume Sentinel-2 examples identify WorldCover.

## Availability extension

Keep retained WorldCover Map tiles for historical obstruction context. The [availability review](availability.md) separates editions from forecasts and receipt from publication. The [route dispositions](dispositions.csv) retain two routes and one archive fallback, defer three hosted route-tier entries and reject rendered imagery for numerical ingestion. The offline proof also checks two-site revision replay and recommendation integrity.


## Client and cost completion, 2026-12-21

The initial uncertainties above are preserved as audit history. This follow-up records documentation evidence and separates Earth Engine access tiers in both CSV tables.

| Client and route | Maintenance, licence and primary evidence | Authentication, costs and selection |
|---|---|---|
| VITO terracatalogueclient, Python, Terrascope catalogue/download | [PyPI](https://pypi.org/project/terracatalogueclient/) records 0.1.19 released 2024-12-10. [Repository](https://github.com/VITObelgium/terracatalogueclient) and [MIT licence](https://raw.githubusercontent.com/VITObelgium/terracatalogueclient/master/LICENSE) establish source and software terms | Registered credentials for downloads. Software has no licence fee, service and local resource costs remain separate. Prefer provider client if collection identity and error contract are established. |
| Google Earth Engine API, Python and JavaScript | [Repository](https://github.com/google/earthengine-api) provides both bindings. [Python registry](https://pypi.org/project/earthengine-api/) records a 2026-12-14 release and Apache-2.0 licence. Documentation evidence supports maintained bindings, without testing compatibility | OAuth and registered Cloud project. [Access guide](https://developers.google.com/earth-engine/guides/access) requires enabled API and permissions. Prefer official client for the hosted route. Eligible noncommercial access and paid commercial use have separate entitlements. |
| Rasterio, Python, public tile/archive/local reader | [Repository](https://github.com/rasterio/rasterio) supplies releases, development activity and BSD licence. Existing quickstart audit identifies 1.4.4 | No credentials for local reads, no software fee. CPU, memory and storage remain local costs. It decodes GeoTIFF and preserves mask/transform metadata. It does not establish acquisition rights or the provider collection identity. |

The provider access guide, linked TerraCatalogue documentation and package registry were checked for provider and community clients for public tiles, Terrascope and archives. No dedicated maintained WorldCover generated client was established in those sources. A generic generated HTTP client would still need the missing catalogue wire contract. Rasterio is the selected standard format reader for tile, archive and cache routes. The provider viewer documentation supplies no numeric class client, so display ingestion remains rejected. For Earth Engine, the official repository and registry cover the provider bindings and generated serialization within those bindings. The community guide request failed during this review, leaving alternative community-wrapper maintenance unverified. No claim of exhaustive absence is made. The existing local Rasterio and Earth Engine recipes supply the method traces, with native execution explicitly pending.

The [pricing page](https://cloud.google.com/earth-engine/pricing) describes monthly platform charges plus compute in EECU-hours and storage in GB-months. Applicable plan, credits, current numeric rates, account currency, quota reset details and overage treatment remain unresolved for this project. Free eligibility does not establish an unlimited allowance. Recheck entitlement and quota before execution and abstain when unresolved. No trial credits are assumed.

| Route and tier | One daily lookup requests and transfer | Thirty lookups | Seven-day retention and computation |
|---|---|---|---|
| Public Map, anonymous | d discovery requests plus one GET, B compressed bytes returned, provider bytes read unknown | 30(d+1) requests and 30B, excluding retries/discovery bytes | At most 7B separate copies, 210B byte-days upper bound, local decode C per lookup |
| Terrascope, registered | q catalogue/auth requests plus one download, B+Q bytes returned | 30(q+1), 30(B+Q) | 7B plus retained metadata, local C, catalogue server work unknown |
| Zenodo/ESA archive | z discovery requests plus one archive GET, A+Z returned bytes | 30(z+1), 30(A+Z) | 7A plus metadata, archive extraction C_a and local decode C |
| Viewer/WMS display | w image/page requests, V returned bytes | 30w and 30V | Up to 7V for diagnostic copies only if permitted, rendering C_v, no usable class output |
| Earth Engine eligible noncommercial | e setup/discovery requests plus one computation, J returned bytes, server input bytes unknown | 30(e+1), 30J plus setup responses | Up to 7J results, 30E EECU-hours, entitlement and quota must be checked |
| Earth Engine commercial paid | Same workload e+1 and J, server bytes unknown | 30(e+1), 30J | Same 7J and 30E, plus applicable monthly platform charge and storage/export charges |
| Synthetic local cache | Zero provider requests, network bytes inapplicable, read L local bytes | Zero network, 30L local reads | One retained immutable fixture F, 30F byte-days if kept throughout, local C only |

All variables are unmeasured workload parameters. Two sites can share one tile only after coverage checks, otherwise multiply downloads by tile count. B/A are full objects, L is actual local blocks read, and a class plus metadata is the logical result. Read bytes need not equal output size. Cost comparison uses requests times rate, returned bytes times egress rate, local CPU time times rate, retained byte-days times storage rate, and hosted compute/platform terms where applicable. Price date is 2026-12-21, rates and currency unknown, so no numeric total is claimed. Discovery/authentication response bytes, retries and exports add to these baseline formulas. Reusing an unchanged tile once reduces transfer to B plus discovery and retention to one B-sized copy. Acquisition rights and attribution remain those of each dataset, separately from software licences.

The offline proof passed after splitting tier identities, as did route parity, CSV structure, relative links and whitespace checks. Live raster decoding, quotas, pixel coverage and operational client parity remain unverified.
