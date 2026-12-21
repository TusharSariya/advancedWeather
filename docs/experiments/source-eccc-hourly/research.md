# ECCC hourly station access comparison

Checked 2026-12-21 UTC for #54; handoff to #17 and parent #50. Documentation and synthetic fixtures only; no provider data requests, dependency installation or spending. Recommend anonymous GeoMet for bounded archive queries, a retained immutable receipt cache for operational replay, and abstention for live visibility until latency and availability are measured. Bulk CSV/XML is an archive fallback, not evidence of historical availability. No measured forecast skill or example-night coverage is claimed.

## Coverage and routes

The frozen [November 2026 audit](../../research/station-audit.csv) has 719 nonempty visibility hours at St. John's International (climate ID `8403505`), and zero at Cape Race (`8401000`). Repeated station/UTC keys add no hours. Audit counts are historical evidence; generated test hours do not recreate those observations. St. John's illustrative point is (-52.71, 47.56), Whitbourne (-53.55, 47.42), longitude first. A station's proximity does not establish representative visibility at either site.

[GeoMet overview](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-geomet/readme_en.md) documents anonymous free access. The [official API guide](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-geomet/ogc_api_en.md) documents feature queries, bbox, datetime, CSV/JSON and paging. Both checked 2026-12-21. Routes are indexed in [routes.csv](routes.csv).

| Route | Layout and intended use | Losses and failure policy |
|---|---|---|
| `climate-stations/items?bbox=-55.5,46.5,-52.5,49.5&limit=500&f=json` | Catalogue discovery, GeoJSON FeatureCollection with features/properties, point coordinates and links. Preserve climate identifier as string (letters occur), station identity, elevation and coverage dates. | Catalogue period is not per-variable coverage. Follow next links until complete; never infer absence from a partial page. |
| `climate-hourly/items?CLIMATE_IDENTIFIER=8403505&datetime=2026-11-01T00:00:00Z/2026-12-01T00:00:00Z&limit=1000&f=json` | Bounded hourly archive subset, one station/time record with numeric nullable variables and quality fields. This is a request specification, not an executed request. | Deduplicate station/UTC keys across pages; inclusive endpoints need explicit half-open local filtering. Corrections can change repeated queries. Missing pages, timeouts, malformed data or access limitation yield incomplete status, never zero visibility. |
| Historical Climate Download Data CSV/XML | Station/month hourly export; retain exact header, station metadata and flags. Discovery uses website StationID, which must be crosswalked to climate ID rather than copied. | Human display and daily bulk summaries are not equivalent hourly data. Exact query parameters and current flag parity remain unverified; use official download controls for a future authorized sample. |

The [Historical Climate FAQ](https://climate.weather.gc.ca/FAQ_e.html?open=Q5) documents CSV/XML downloads and varying station intervals (checked 2026-12-21); a separate FAQ URL redirected to the search page during this check. [Historical search](https://climate.weather.gc.ca/historical_data/search_historic_data_e.html) offers daily multi-station alternatives, which lose the hourly target window. No retirement notice for these routes was established. No mirror was validated as equivalent. Hourly observation resolution is not delivery cadence: latency, correction frequency, update SLA and station-specific archive start/end must remain unknown until verified. Archive exports do not provide an immutable historical revision ledger.

## Field and time contract

Use the [#16 proposal](../16-snapshot-time/README.md) with an explicit observation mapping. The native names below are mapping candidates supported by the frozen audit/query conventions and client source, not a remotely validated complete schema. Preserve the full original properties before normalization; require an authorized schema sample before implementation.

| Native evidence | #16 field and gap |
|---|---|
| `CLIMATE_IDENTIFIER`, station name; geometry and elevation | provider=ECCC; product=climate-hourly; product_version unknown, unversioned collection. Site string retained. Grid is station point; preserve CRS from collection; vertical datum/height convention unknown until evidenced. |
| `UTC_DATE`, `LOCAL_DATE`; CSV Date/Time (LST) | valid observation instant; preserve native text, scale and offset. Prefer evidenced UTC. Local standard time is not daylight-saving civil time. Never join on a date alone. Accumulated precipitation needs interval semantics separately. |
| Visibility; temperature/dew point; wind; humidity/pressure | variable and native units: visibility km, temperature °C, wind speed km/h, direction tens of degrees, RH %, station pressure kPa are candidates requiring schema/header confirmation. Numeric null stays unknown; retain native quality flags and censoring. No value substitution from neighbouring stations. |
| No established issue/publication fields | issued and published missing if absent; unknown when interpretation is unresolved. Observation time is not issue time. #16's forecast issue requirement cannot silently be bypassed: observation eligibility policy remains a downstream decision. |
| First complete receipt | adapter-generated receipt event, UTC and payload reference; unavailable for old downloads, so unknown. Export time cannot replace it. |
| Corrections without ordered revision evidence | revision unknown; changed payload creates new immutable content, not a fabricated provider revision number. Conflicting values for same station/time require reconciliation. |
| No forecast run/member | run not applicable; member not applicable to observation (do not invent ensemble membership). #16 schema needs explicit observation representation. |
| Payload, rights, retention and decision metadata | adapter-generated snapshot/content IDs, checksum, schema/policy versions, immutable manifest, decision exclusions and receipt events. Preserve source licence/version; receipt history not supplied by archive. |

[Technical documentation](https://www.climate.weather.gc.ca/doc/Technical_Documentation.pdf) supplies element/flag definitions; [Wetterdienst time-reference notes](https://wetterdienst.readthedocs.io/en/latest/data/time_reference.html) document its UTC_DATE handling (checked 2026-12-21). Keep camera, visual and telescope outcomes separate: station visibility is none of those outcomes.

## Cost and rights, dry estimates

Price date 2026-12-21; currency CAD for provider access comparison. GeoMet access charge is CAD 0, with no account or billing account required by the anonymous route. There is no verified registered-free, trial-credit or paid priority tier for these collections; do not invent allowances. Bulk public downloads have no verified tariff in the reviewed FAQ, so their tariff is unknown. Self-hosting a permitted cache is a local architecture option, not another original source or a free cloud allowance.

[Usage policy](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/usage-policy/readme_en.md) says contact MSC at 86,400 requests/day or higher and allows restricting persistent excess. This is a user/application usage threshold, not a purchased quota, guaranteed allowance or documented reset clock. Use meaningful User-Agent, caching and bounded requests. Stop on throttling; do not evade limits with fallback traffic. Large archive building needs a separately approved suitable distribution route.

Let S be station catalogue bytes, P hourly page bytes, p pages per lookup, B monthly file bytes and t local compute seconds. One lookup means one station's bounded hourly window, after catalogue discovery. Byte sizes are unknown because no data was read. No compression ratio or backend scanned byte estimate is available.

| Route | One lookup requests / returned bytes | 30 daily lookups | Seven-day rolling retained payload | Cost |
|---|---|---|---|---|
| Catalogue, cached | 1 / S (or multiple pages) | 1 if unchanged; 30 if refreshed daily | S, or 7S if immutable daily editions | provider 0; storage/compute/egress local rates unknown |
| Hourly API | p / pP | 30p / 30pP | 7pP | provider 0; local compute 30t and storage/egress unknown |
| Monthly file | 1 / B | 30 / 30B naive; cache may reduce identical versions | 7B worst case daily versions | provider tariff unverified; local rates unknown |
| Local synthetic cache | 0 / fixture bytes | 0 network | one fixture | network terms inapplicable; no purchased resources |

Provider backend bytes read and compute are unknown for all remote routes; client bytes read equal returned bytes plus unknown protocol overhead. Client/cloud egress is not guaranteed free. Total local charge = compute seconds × rate + retained byte-time × rate + egress bytes × rate. No cloud rates selected and no overage authorization granted. Retain receipt metadata longer than seven days if future replay requires it; seven-day payload retention cannot support older exact replay without separate retained representations.

[ECCC Data Services End-use Licence v2.1.1, August 2026](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/licence/readme_en.md), reviewed 2026-12-21, allows copying, adaptation and distribution including commercial use subject to attribution and exclusions for third-party rights and other protected content. Preserve originator credits and licence link; do not imply endorsement. Check the licence attached to a future bulk file before redistribution. Documentation repository licensing is not a substitute for data licensing. No real payload is redistributed here.

## SDK matrix, checked 2026-12-21

| Client / language / maintainer | Maintenance and licence evidence | Coverage, auth and costs |
|---|---|---|
| OWSLib / Python / geopython | [Repository](https://github.com/geopython/OWSLib), [registry release history](https://pypi.org/project/owslib/), BSD-3-Clause; ongoing repository and published version history, exact deployment pin not selected | Standard OGC Features retrieval for both collections; anonymous GeoMet, no client fee. Retains raw JSON properties and links; no ECCC field normalization guarantee. |
| Wetterdienst / Python / earthobservations | [Registry](https://pypi.org/project/wetterdienst/), [ECCC implementation](https://raw.githubusercontent.com/earthobservations/wetterdienst/main/src/wetterdienst/provider/eccc/observation/api.py), MIT; active source and release history, pre-1.0 compatibility caution | ECCC observation retrieval and catalogue support, UTC conversion and normalized quality. No account for source. Conversion may lose exact original representation; raw provenance preservation not verified. |
| Python csv / Python / PSF | [csv docs](https://docs.python.org/3/library/csv.html), maintained standard library under [Python licence](https://docs.python.org/3/license.html) | `csv.DictReader` decodes local bulk CSV only; no downloader, authentication or network cost. Header and flags preserved as strings; not a provider SDK. |
| Provider SDK / generated OpenAPI client | Searched official GeoMet overview/API guide and ECCC open-data repository; no dedicated supported product SDK identified | OpenAPI documentation exists, but no maintained generated ECCC client verified. Negative finding is bounded to these sources; additional clients may exist. |

Prefer OWSLib for a future bounded query because it exposes the source representation directly, subject to integration validation. Wetterdienst is a credible higher-level candidate but its transformations need field/flag parity checks first. For existing downloaded CSV use the standard reader. Raw HTTP is not justified for OGC queries while OWSLib is adequate; bulk retrieval remains a client gap, and should await a verified documented download mechanism.

[OWSLib source](https://raw.githubusercontent.com/geopython/OWSLib/master/owslib/ogcapi/features.py) traces `collection_items` to collection/items and converts `datetime_` into the query's datetime parameter. Documentation-only pseudocode, never executed:

```python
from owslib.ogcapi.features import Features
client = Features('https://api.weather.gc.ca', timeout=30)
page = client.collection_items('climate-hourly', CLIMATE_IDENTIFIER='8403505',
    datetime_='2026-11-01T00:00:00Z/2026-12-01T00:00:00Z', limit=1000)
# Preserve page, properties, flags and links; inspect next before declaring complete.
# Record complete receipt only after all required pages validate.
```

HTTP exceptions, throttling, incomplete paging and malformed fields must remain explicit failures; actual client exception shapes/retry behavior have not been executed. A client cannot recover missing publication/receipt history. The local proof uses `json.loads` and `csv.DictReader` without dependencies and demonstrates conservative fallback, not network-client integration.

## Reproduce and hand off

Run `python3 -B docs/experiments/source-eccc-hourly/proof.py`. [fixture.json](fixture.json) is synthetic: decision 2027-01-10 00:00 UTC (Jan 9 20:30 America/St_Johns), target 02:00 UTC. A and B are prior observations of the same 23:00 slot, not forecasts for the future target. Their synthetic revision order is stipulated solely for the test. B first received 00:10 cannot influence 00:00. C has unknown receipt and missing visibility despite an earlier export time.

Expected and actual: PASS, frozen audit=719; synthetic duplicate adds zero; Cape Race remains unknown; cutoff selects A then B at equality; unavailable/over-quota primary uses only an eligible cached A, otherwise abstains; malformed status raises the expected error. Fallback does not change the selected observation, and cannot promise current freshness. These are reduced selection vectors, not a full #16 validator.

#17 should use archive data as outcome/context only, preserve unknown labels and request a separate observation-time policy. Historical operational replay requires retained original receipts and versions; archive-only provider-public reconstruction is also unsupported without publication evidence. Live use remains unknown until cadence, latency, freshness policy and sample field parity are validated. Evidence that could reverse abstention: documented timely publication plus measured complete receipt and station-variable coverage. Shared inventory remains unchanged under this issue's write boundary. No implementation, field validation or merge is included.
