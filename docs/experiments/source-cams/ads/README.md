# ADS execution contract

Checked 2026-12-21. [Provider setup](https://ads.atmosphere.copernicus.eu/how-to-api) recommends cdsapi and exposes the processing API through a generated request. [Official processing implementation](https://github.com/ecmwf/ecmwf-datastores-client/blob/main/ecmwf/datastores/processing.py) wraps the SDK selection dictionary under inputs for execution POST. The response monitor link becomes an SDK Remote object. The [client implementation](https://github.com/ecmwf/ecmwf-datastores-client/blob/main/ecmwf/datastores/client.py) supplies PRIVATE-TOKEN and User-Agent headers. This scoped OpenAPI covers submission, monitor and results. Catalogue and opaque file URLs remain outside the verified schema.

[OpenAPI](openapi.json) and [examples](examples.json) describe synthetic JSON bodies. The required inputs object and response links follow client consumption. Additional properties remain allowed because the complete provider schema is unverified. The variable spelling is supported by the official variable table linked below. Other form constraints must be regenerated before execution. The schema uses the successful 2XX class and makes no exact-status claim. Exact status/error distribution remains unverified. Monitor URLs are returned, never constructed from the synthetic example.

[Recipes](recipes.py) defaults to printing SDK input. Explicit --execute invokes cdsapi after separate account and terms setup. No client is imported or instantiated by default. Execution returns SDK retrieval behavior and a downloaded GRIB file, not the JSON acceptance envelope. Charts have no evidenced numeric API and the web form uses this same service. Advanced client use is optional and incubating.

Retain original initialization, lead, parameter, wavelength, grid and missing masks when decoding GRIB with cfgrib/ecCodes. NetCDF conversion can change naming and dimensions and needs parity checks. Successful submission is insufficient for first receipt. Follow the monitor until successful, complete the download and validate its content before recording receipt.

Registered access needs manual terms acceptance. Quotas, queue latency, numeric pricing, account eligibility and retention terms remain unresolved as detailed in the parent report. Do not blindly resubmit a timed-out POST. Inspect known job status before a bounded retry. Pagination concerns catalogue/list operations outside this subset. Failed or unknown status yields abstention. Job timestamps describe processing, not forecast publication.

Offline body validation uses python -B scripts/source_contracts/validate.py docs/experiments/source-cams/ads with the shared tools available on master. This older branch can use an isolated copy of those tools. The root proof tests synthetic scientific and replay semantics. Neither establishes wire compatibility.


## Completion and file transfer

The official processing source cited above follows the response monitor link. GET jobs/{job_id} returns status and optional metadata. Running and accepted remain pending. Successful allows fetching the results link, with jobs/{job_id}/results as the client fallback. Failed, rejected, dismissed and deleted produce processing errors. An unknown status must fail closed. Native examples cover pending, successful, failed, result asset and JSON error.

Results.asset.value contains href, file:size and type. The SDK resolves href relative to the result response URL, transfers the bytes and checks file size. Opaque or signed locations are returned by the provider and are never synthesized by these fixtures. They have no stable endpoint contract here. JSON job success alone does not prove a complete GRIB file. A byte-count mismatch must remain unavailable.

The client sends PRIVATE-TOKEN and User-Agent for processing requests, JSON content for submission and optional log/request/logStartTime query parameters when inspecting progress. Returned dates are processing timestamps. Binary payload masks, grid and scientific units require local decoding. Retrying a submission can duplicate work, so retain the monitor URL and bound polling/retries. Do not log tokens or signed links.

The [official variable table](https://confluence.ecmwf.int/pages/viewpage.action?pageId=673323626), inspected 2026-12-21, identifies total_aerosol_optical_depth_550nm, short name aod550, parameter 210207 and dimensionless units. This archived documentation version is dated May 2026. The current download form did not expose its selection schema to the documentation browser. Full request spelling, format and allowed date/lead combinations still require current-form confirmation. The public download page displays a CC-BY licence label. Exact version and applicable terms remain to be checked.
