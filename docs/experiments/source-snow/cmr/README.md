# CMR snow discovery

[OpenAPI](openapi.json), [examples](examples.json) and [recipe](recipes.py) describe a selected native operation documented in the [CMR search API](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html), checked 2026-12-21. Additional fields are permitted to preserve provider metadata. Required feed and entry describe the selected JSON profile. Optional entry fields include id, title, UTC time bounds, updated and link objects. Links may be absent. Empty results are valid. No null substitute is defined for missing optional properties.

Example request is GET `/search/granules.json?short_name=MOD10C1&version=007&temporal=2027-01-09T00%3A00%3A00Z,2027-01-10T00%3A00%3A00Z&bounding_box=-53.55,47.42,-52.71,47.56`. Match it to the synthetic-match response. GET has no request body. Authentication is not required for public discovery. Download authentication is a separate service and remains uncovered.

Follow response Search-After using the CMR-Search-After request header for further pages with the same filters. Do not combine changing filters with cursors. CMR-Hits counts matches. Preserve unknown entry keys. Current quota and retry limits remain unverified. Treat 429 and server failures as unavailable and use bounded backoff only in a future adapter. Default example is synthetic text, with actual error MIME and shape unverified. Pagination, auth, redirects and real payload fidelity have not been exercised.

Recipe execution prints SDK arguments without network access. Calling search_with_client explicitly would invoke Earthaccess search_data and requires separate operational authorization. This recipe does not download or decode pixels. Product-specific retrieval remains incomplete.
