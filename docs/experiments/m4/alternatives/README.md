# Other forecasts qualification (#463)

Audit: 2026-12-22. No provider data acquired by this worker. A subsequent controller capture verified one shared hour at both towns; see the
controller update below. Forecast skill and Canadian ensemble coverage remain unverified.

[ECMWF open-data documentation](https://www.ecmwf.int/en/forecasts/datasets/open-data)
qualifies total cloud cover, CC-BY-4 reuse with attribution, 0.25-degree IFS
and a short rolling archive. Forecast cadence must be preserved; no hourly
interpolation is justified. The target is 2026-12-23 00Z (December 22 20:30
America/St_Johns), at St. John's (47.56, -52.71) and Whitbourne (47.42, -53.55).

[Current ECCC notice](https://comm.collab.science.gc.ca/mailman3/hyperkitty/list/dd_info%40comm.collab.science.gc.ca/2026/12/)
plans REPS withdrawal early February 2028, with GEPS expected to improve to
15 km. This supersedes the inventory's autumn 2027 expectation; historical
audit entries were not edited. Cloud field/member coverage remains unverified.

[ERA5 documentation](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels?tab=overview)
describes hourly reanalysis with delayed updates. It is historical reference,
never forecast-time evidence; its uncertainty ensemble is not a departure forecast.

## Capture handoff

Operator-only `poc/map/server/m4/alternatives/capture.py` proposes one index
and one range request, 10 MiB total and 60 seconds, no redirects or retries,
using the shared #458 cache and campaign ledger. The exact 20261222 00Z IFS
control 24h file follows the [official naming contract](https://confluence.ecmwf.int/spaces/DAC/pages/738041084/ECMWF+open+data+file+naming+and+formats).
The [single-field guide](https://confluence.ecmwf.int/spaces/DAC/pages/738041083/ECMWF+open+data+getting+the+data)
verifies JSON lines with `_offset` and `_length`. Unknown level metadata fails
closed. An operator must review and confirm preflight before invocation. Store
locally with ECMWF attribution and explicit expiry; no refresh schedule. Decoder
requires ecCodes >=2.42. Release remains unknown until supported by evidence.
Capture has not been executed or transport-tested; review before use.

The offline validator preserves member and UTC validity, rejects late receipt,
missing anchors, stale and malformed values, and projects only public values.
It consumes decoded points; it does not decode GRIB or establish provenance by
itself. The integrated panel reports these gaps without silently fetching.
Cache reuse and real decoder-to-panel integration remain unverified.

## Verification

`PYTHONPATH=poc/map/server python3 -B -m unittest discover -s poc/map/server/m4/alternatives -v`
passed 7 synthetic contract tests. Fixtures are not field observations.
`npm ci --offline --prefix poc/map/web --no-audit --no-fund` and
`npm run build --prefix poc/map/web` passed (Vite 8.4.5; existing chunk-size warning).
`git diff --check` passed. Worker acquisition requests/bytes/cost: 0/0/USD 0;
public documentation browsing excluded. No private payload retained.

## Controller capture update

The orchestrator subsequently acquired 41,544 index bytes and 470,554 GRIB
bytes in two anonymous GETs, USD 0. Independently read retained raw GRIB offline:
ECMWF centre `ecmf`, edition 2, paramId 164 / tcc, `entireAtmosphere` level 0
(index category `sfc`), fraction units, instantaneous step 24, initialization
20261222 0000, validity 20261223 0000, fc/oper, regular_ll 1440 by 721.
Receipt: 2026-12-22T15:16:10.704499Z; actual release unknown.
Nearest town cells both report 100% cloud. M3 `demo/comparisons.json` at this
same hour reports HRDPS 67.725% and 95.5%, differences +32.275 and +4.5
percentage points. This is one forecast comparison, not measured skill.
Native cadence is not resampled, and control is not an ensemble probability.

The root-only `python -m m4.alternatives.project` writes a derived local #458
cache entry after ecCodes decoding. It inherits raw rights and retention,
retains raw receipt and unknown release. The browser reads derived JSON without
ecCodes or acquisition. Earlier statements that capture and transport testing
were unverified describe the initial checkpoint; synthetic transport tests now
cover 18 HTTP/time combinations including redirects, denial and cache reuse.

## Regional IFS rendering

The regional projection contains 221 native 0.25-degree cells across 46–49°N
and 55–51°W. The map colours total cloud from dark blue at 0% to white at 100%.
Cell footprints extend half a grid interval around each centre. Missing values
remain transparent. Changing hour or choosing HRDPS removes the IFS overlay.
Source receipt, native indices and the two-town comparison remain available.

The operator projection now writes a separate tcc-regional record bound to the
raw digest, rights and expiry. The HTTP reader validates coverage and values
without decoding or acquiring provider data. Run the existing projection command
with the ecCodes environment after review. Older caches need that explicit local
projection before this view becomes available.

Ten Python tests and the production build passed. A projection in an isolated
SQLite backup produced 221 cells and matched both independently decoded nearest
points exactly. The regional browser check passed at 320 and 1280 pixels,
including keyboard selection, changing time, missing records and zero external
requests. It used the real derived response from that isolated copy through the
IFS_TEST_RESPONSE environment variable. The shared cache was unchanged.

Rerun with PYTHONPATH=poc/map/server and the ecCodes Python environment using
unittest discovery in poc/map/server/m4/alternatives. The browser entry point is
poc/map/e2e/m4/alternatives/regional.mjs and accepts BASE_URL.
Canadian ensemble and ERA5 data gaps remain open. One retained IFS hour provides
no additional temporal coverage. Handoff to #474 and #475 includes the explicit
projection and these limits. Incremental provider requests and spend were zero.

Review follow-up preserves verified town values when the regional projection has
never been created. An existing stale or corrupt regional record fails closed.
Both paths retain raw digest, rights and expiry verification. Tests exercise a
legacy cache and a corrupt regional record alongside a valid legacy record.
The map subscribes to style readiness and clears its layer on hour changes.
The regional browser check verifies successful source/layer creation and removal.
The existing #502 browser suite also passes at both widths against the unchanged
shared cache.

## ERA5 historical view

The read-only history endpoint returns thirteen retained 9×11 ERA5 crops,
four hourly frames on December 23, 2025 and the 01 UTC frame for 2016–2024.
Eight fields retain native fractions, kelvins and wind components in m/s.
The decoder verifies NPY shape, field order, byte order, native masks,
metadata time and grid before exposing cells. Receipt and digest accompany
each frame. No operational forecast clock consumes this historical product.

The historical controls display native cells and a total-cloud mean for the
same December 23 hour across ten years including 2025. It is an example
baseline, not a climate normal. Individual masks and sample counts survive.
The initial centre sample for 2025 at 00 UTC is 0.977081298828125 total cloud.
Its ten-year 01 UTC baseline is 0.7264263361692429 from ten samples.

Eleven Python tests and the production build pass. The real retained browser
check at 320 and 1280 passed keyboard activation, hour and variable changes,
regional rendering and missing-data handling with outbound traffic denied.
Run the alternatives unittest discovery and e2e/m4/alternatives/history.mjs
with BASE_URL pointing to the local server. No data was downloaded, projected
into production or published as raw records by this worker. Cost was zero.

The API /api/extensions/v1/m4_alternatives/history supports #538 with fields,
units, frames, per-cell values/masks and the baseline/count array.
Canadian ensemble capture remains open. Earlier ERA5 gaps above describe
the earlier checkpoint.

Review corrections use centre index 49. Exact asset attribution, native time and
receipt ordering are verified. Empty coverage is unavailable. Baseline cells
include actual sample dates and counts. New reads and closing the history view
invalidate pending responses. Masked centre values display unknown. Local times
use America/St_Johns alongside UTC.
