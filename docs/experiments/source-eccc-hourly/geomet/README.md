# GeoMet climate features

Checked 2026-12-21 UTC against the [official API guide](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-geomet/ogc_api_en.md) and [OWSLib implementation](https://raw.githubusercontent.com/geopython/OWSLib/master/owslib/ogcapi/features.py). [Research](../research.md) supplies dated SDK maintenance, licence, usage and costs. These are two collection operations on one independent API, not separate weather services.

[OpenAPI](openapi.json) is a selected documentation profile, not provider-generated schema. [Examples](examples.json) bind four synthetic bodies to exact GET operations and success/default-error statuses. Native properties remain open because no current provider payload or queryable schema was requested. UTC_DATE and VISIBILITY example spellings follow the reviewed ECCC client conventions, not a claim of validated full schema. Required envelope fields: type=FeatureCollection and features array; each feature has type, geometry and properties (latter two may be null). IDs, links and counts are optional. No issue, publication or first-receipt time is invented.

Concrete matched request examples (not executed):

```http
GET /collections/climate-stations/items?CLIMATE_IDENTIFIER=8403505&limit=1&f=json HTTP/1.1
Host: api.weather.gc.ca
Accept: application/geo+json
User-Agent: advanced-weather-research

GET /collections/climate-hourly/items?CLIMATE_IDENTIFIER=8403505&datetime=2026-11-01T00%3A00%3A00Z%2F2026-11-01T01%3A00%3A00Z&limit=1&f=json HTTP/1.1
Host: api.weather.gc.ca
Accept: application/geo+json
User-Agent: advanced-weather-research
```

Responses match `stations-success` and `hourly-success`: selected synthetic first pages, not complete coverage. GET has no body. CLIMATE_IDENTIFIER is a string (not the portal StationID). Optional query parameters are f=json, positive limit, nonnegative offset, bbox as comma-separated west,south,east,north in longitude/latitude degrees, and datetime ISO instant or interval. Server maximum page size remains unverified. Follow next links with bounded host-checked pagination in future implementation; the recipe deliberately returns only one page. Coordinate pairs are longitude/latitude; observations have no model grid/member. Visibility example null remains unknown; native units and time semantics need the validation described in research.

SDK input is `Features(...).collection_items('climate-hourly', datetime_=..., ...)`; OWSLib serializes datetime_ as datetime and returns decoded dictionaries. Wire JSON contains no Python types. [recipes.py](recipes.py) imports OWSLib only after explicit --execute; default execution/import has no network side effects. It does not claim to preserve HTTP response headers or implement complete paging, retry or receipt logging. Errors propagate to caller; no weather value is substituted.

Anonymous access has no provider usage fee; no billing account or documented paid upgrade. Usage policy threshold is 86,400 requests/day, not an entitlement. Latency, current quotas and reset clock remain unknown. Retry only bounded transient failures after honoring any Retry-After; no automatic retry is implemented. Invalid parameters, throttling and unavailable service must stop the query. Exact HTTP error bodies/status mappings were not verified, so default errors use explicitly synthetic opaque text; they are not a claimed native JSON error model. Content-type negotiation and full field compatibility require a future authorized integration check.
