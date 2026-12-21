# Public Map object contract

Checked 2026-12-21 against [provider delivery documentation](https://esa-worldcover.org/en/data-access). [OpenAPI](openapi.json) covers anonymous GET for one known Map filename. [Examples](examples.json) contains a clearly labelled binary placeholder. [Recipe](recipes.py) reads an existing local GeoTIFF using Rasterio.

Request has required filename path parameter, no body and no required authentication header. Obtain the exact filename from a verified catalogue before requesting it. There is no paging within an object. A successful response contains GeoTIFF bytes. MIME, headers, partial content, conditional requests and error body structure are unverified, and the binary placeholder cannot validate TIFF encoding. No invented JSON errors are supplied. Do not retry a missing tile indefinitely. For transient failures use capped retries and then same-edition cache or unknown. Quotas and retry headers require further evidence.

OpenAPI describes the HTTP download. Rasterio returns Python dataset and masked-array objects, with tags, CRS, nodata and bounds retained by the local recipe. The sidecar and proof in the parent directory describe the synthetic local interpretation. Hosted services have explicit gaps in the parent comparison and no invented operations.
