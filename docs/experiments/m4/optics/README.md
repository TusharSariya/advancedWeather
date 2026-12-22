# Optical source qualification

Refs #467. Audit: 2026-12-22. Local implementation with an operator-acquired retained astronomy sample.

The Optical conditions panel switches among three documented source candidates. Astronomy exposes retained raw categorical evidence; CAMS and FireWork remain blocked. No simulated values are displayed as real observations. Vertical support and units are shown separately from field meaning. Source selection performs zero network requests. Explicit astronomy inspection reads local derived cache JSON. Initialization, complete receipt and validity are retained; actual release remains unknown.

## Documentation findings

The [official June 2025 announcement](https://comm.collab.science.gc.ca/mailman3/hyperkitty/list/dd_info%40comm.collab.science.gc.ca/2025/6/) describes operational RDPS seeing and transparency indices on a 10 km rotated latitude/longitude grid, hourly through 84 hours. Example filename: `20250612T12Z_MSC_RDPS_SeeingIndex_EAtm_RLatLon0.09_PT029H.grib2`. It schedules retirement of the legacy alpha 35 km product. This supersedes reliance on that legacy candidate, but does not establish a current exact object or its receipt time.

The [current FireWork documentation](https://eccc-msc.github.io/open-data/en/msc-data/nwp_raqdps-fw/readme_raqdps-fw/) marks the dataset retired. Do not infer availability from older download instructions. CAMS remains an authenticated, licence-dependent candidate from the existing inventory, with no new acquisition qualification here.

No current exact object and complete rights/retention/service-limit review was established. Consequently no guarded capture request was submitted. No source adopted and historical inventory audit dates unchanged. Operational astronomy merits a separately qualified exact-file request through #458; workers must not discover or download payloads themselves.

## Offline verification

Run from the repository root:

```sh
node poc/map/e2e/m4/optics/check.mjs
npm ci --offline --prefix poc/map/web --no-audit --no-fund
npm run build --prefix poc/map/web
git diff --check
```

Ten synthetic assertions cover the valid case, missing input, unknown level, stale initialization, malformed value, late receipt, wrong unit, unknown quality and mismatched validity, plus catalogue cardinality. Freshness uses an explicitly provisional 24-hour initialization-age ceiling, not an asserted provider SLA. The pure validator is preparatory and is not used to certify any provider sample. The UI never calls a provider or local acquisition endpoint. Cache reuse is not applicable because no optical sample exists.

Baseline difference: M3 total cloud does not supply turbulence, aerosol column optical depth or surface PM2.5. Both public illustrative anchors have raw astronomy codes at the shared 2026-12-23 01:00 UTC hour; categorical interpretation remains unqualified. No site ranking or telescope sharpness inferred. UTC validation is exact; local display awaits actual validity metadata.

Operator capture: 2 provider requests, 1,778,516 bytes, $0. Retention follows the original cache expiry. No credentials or private coordinates. Public documentation was read through web search only. No field observations, calibration evidence or independent provider-readout match exists. Acceptance requiring a retained sample remains open. Browser integration and actual visual interaction still require orchestration verification; TypeScript production build is checked locally.

## Subsequent operator capture handoff

The orchestrator subsequently captured two exact operational RDPS astronomy objects independently of this worker. The read-only `/api/extensions/v1/m4_optics/evidence` route now inspects those existing cache objects with SQLite `mode=ro`, verifies original metadata/payload digests, rights, revocation, retention expiry, initialization, validity, parameter and atmospheric level. It does not instantiate the mutating cache controller. Missing, expired or invalid objects return no values. The operator can run `PYTHONPATH=poc/map/server /tmp/m3-368-env/bin/python -m m4.optics` to print a derived JSON projection without writing the campaign cache.

Nearest-point decoding is cross-checked against the indexed values array (two ecCodes access paths, not independent decoder implementations). Native categorical codes are displayed without assigning physical units or qualitative labels because ecCodes reports unknown names/units. The WMO registry search did not establish authoritative semantics for parameters 0/19/38 and 0/19/39; the exact filename announcement alone does not qualify a category scale. This semantic gap remains open. The UI exposes original complete receipt, unknown release, UTC initialization and validity displayed in America/St_Johns. It is historical evidence and does not certify current freshness. Raw source bodies and private capture details are not committed.

The operator projection command is now `PYTHONPATH=poc/map/server /tmp/m3-368-env/bin/python -m m4.optics --project`. This explicit command alone writes a derived cache object; it performs no acquisition. The server reads derived JSON and checks both original objects via read-only SQLite, requiring no ecCodes installation. Worker read-only `decode()` succeeded with seeing codes 2/1 and transparency 0/0 at native indices 578860/573155. Original receipts were 2026-12-22T15:15:41.264747Z and 15:15:42.301656Z. These observations supersede the earlier unexecuted-decode limitation. No category labels or physical unit interpretation is claimed.

Production browser rerun: start the documented server on port 49577 and run `node poc/map/e2e/m4/optics/browser.mjs` after operator projection. Uses installed Chrome and blocks external origins at both 320 and 1280 widths. Missing Playwright bundled Chromium required using the existing Chrome channel; no browser download performed.

## Native regional samples

The operator projection now stores 63 distinct native cells for each optical
field, selected by a regular set of geographic queries around the two towns.
ecCodes nearest geographic lookup supplies actual cell coordinates. Its returned
value must match the indexed values array. The native latitude arrays use a
rotated frame and are unsuitable as geographic map coordinates directly.

The panel renders seeing codes at those native centers. Colors identify integer
codes 0–5 with their meaning explicitly unqualified. Missing cells stay absent.
Town markers use actual centers when available. The earlier town-only derived
record remains a fallback when the regional projection has never been created.

Run the existing operator command with --project to write the regional revision.
The HTTP reader performs no decoding or acquisition. Raw receipts, digests,
rights and expiry remain checked. The isolated check is
PYTHONPATH=poc/map/server python -B -m m4.optics.check_regional with the existing
ecCodes environment. It copies SQLite through its backup API before projection.
No shared cache write or provider request occurred in worker verification.

Build, repository tests and the retained projection check pass. Browser rendering
of the new region remains for review. CAMS, FireWork, native category definitions
and additional valid hours remain unavailable. #467 stays open.

Review verification adds a keyboard field selector for seeing and transparency.
Only unmasked cells count as rendered. Invalid coordinates or codes withhold the
response. Both the regional browser check and existing source-04 suite pass at
320 and 1280 pixels with zero external requests. The new check uses the actual
temp-copy projection response. Set OPTICS_TEST_RESPONSE when running
m4.optics.check_regional to save that private response, then pass the same path
and BASE_URL to poc/map/e2e/m4/optics/regional.mjs. No raw records enter Git.

## Retained CAMS optical depth

The CAMS panel displays ten native aerosol optical-depth bands at 00 and 03 UTC
on December 23, from the December 21 12 UTC initialization. Each crop has
48 native cells. The selected band names the species and wavelength. Values are
dimensionless column optical depth, with native masks and unknown forecast error.
They do not establish local seeing or telescope performance.

The read-only endpoint /api/extensions/v1/m4_optics/cams returns frames with
asset, valid time, initialization, receipt and digest, and layers with band,
units and cells. Each cell retains longitude, latitude, value and mask.
Metadata and NPY records pass existing cache integrity, rights and expiry checks.
The standard-library decoder validates little-endian float32 shape and paired
masks. All 960 values matched an independent NumPy decode offline. Crop placement
uses native affine coordinates with half-pixel centers and the recorded crop
offsets. Attribution is Copernicus / ECMWF via Google Earth Engine.

Build, two retained/corrupt tests and Chrome at 320/1280 passed. The browser
checks band selection, both valid hours, missing hour, missing response and
zero external requests. Existing RDPS source-04 checks also pass.
Run PYTHONPATH=poc/map/server python -B -m unittest m4.optics.test_cams and
BASE_URL pointing to the local server with node poc/map/e2e/m4/optics/cams.mjs.
No worker provider requests, credential reads, shared-cache writes or spending.
#507 can use this endpoint. FireWork and physical RDPS category definitions
remain unavailable. Broader #467 acceptance stays open.

Review checks bind each crop to its exact public asset attribution and require
metadata receipt before pixel receipt. Native initialization, lead hour and
valid time must agree. All selected band grids and dimensions must match.
The API includes atmospheric-column level, numeric wavelength in nm, species,
retention expiry and the retained usage terms and local noncommercial role.
The panel shows UTC alongside America/St_Johns, initialization and expiry.
Loading, missing and invalid inputs disable band controls. Build, retained
checks and both browser suites pass again.
