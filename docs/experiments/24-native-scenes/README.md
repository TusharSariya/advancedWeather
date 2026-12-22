# Native navigation follow-up (#403)

## Accepted provider-data checks

Checked 2026-12-22 against the revised #403 scope. All three retained GOES
comparisons reproduce from the local cache. The provider-data checks below pass.
No new download or spending was needed. Attribution is NOAA GOES-R ABI.

| Requirement | Evidence and result |
|---|---|
| Three native scenes, identifiers, values and masks | Nine retained C13, ACM and HT objects decode byte-for-byte to [native evidence](native-evidence.json). Each source has a pinned generation, receipt, scan interval, native grid and quality metadata. |
| Native placement and height sensitivity | [Comparisons](comparisons.json) reproduce exactly for all three scans. They retain native footprint differences, categorical masks, assumed height vectors and UTC angular sectors. The forward-coordinate fixture checks the projection at the reference site. |
| Observer range diagnostic | The flat 2 km layer at 10 degrees gives 11.342563639 km. The horizontal range tends to zero at zenith. This is an assumed geometry calculation. |
| Missing or invalid input | Twelve tests cover failed retrievals, bad quality, invalid pixels and heights, missing or mismatched products, changed units and projection metadata. Hidden lower cloud remains unknown. |
| Offline reproduction | The decoder reads retained SQLite rows in read-only mode and checks integrity, expiry and digests. Both regenerated JSON outputs match the committed artifacts. |

This satisfies the revised local evidence requirements of #403. The orchestrator
can review this evidence for closure after merge. Handoff to #6, #25, #466, #474
and #475 is the small native grid and the comparison artifact, with their source
times, units and uncertainty intact. Regional imagery and UI rendering remain
downstream work. The actual scans show high cloud. They establish neither fog
absence nor a clear lower layer. No field campaign, external coastline landmark
or prescribed weather-case mix is a release prerequisite for this issue.

## Retained native results

The orchestrator acquired nine native objects and nine listings: 151,735,838 bytes, USD 0. This worker made no provider requests. [Decoder](decode.py) opened only retained `goes19-native-403` rows using SQLite `mode=ro`, checked database integrity, rights, expiry and metadata/content digests, then read netCDF in memory with local libnetcdf. It never constructs the writable cache or changes campaign state. Raw payloads remain outside Git.

[Native evidence](native-evidence.json) retains exact source URIs/generations, SHA-256, receipt times, platform/instrument, scan intervals, creation times, projection parameters, product quality definitions, native indices and 5-by-5 sampled grids. [Comparisons](comparisons.json) retain per-scan categorical masks, unknown lower layers and angular sectors, and height-sensitivity vectors. These are actual native samples, distinct from unchanged M3 synthetic diagnostics.

| Scan start UTC | C13 brightness K | ACM / DQF | Nearest HT km / DQF | Height-adjusted horizontal shift km |
|---|---:|---|---|---:|
| 2026-12-21 16:00:20.5 | 241.410 | cloudy / good | 8.099 / good | 13.321 |
| 2026-12-22 03:00:20.3 | 239.259 | cloudy / good | 8.653 / good | 14.228 |
| 2026-12-21 20:00:20.2 | 228.443 | cloudy / good | 9.377 / good | 15.414 |

All are G19 full disk, with roughly 9.5-minute scan intervals retained separately from creation and actual receipt (2026-12-22 15:21 UTC). Neither creation nor receipt establishes availability at a past observing decision. Individual pixel scan times are unknown. Display timezone remains America/St_Johns; the second window is December 21 at 23:30 NST.

CMI/ACM nearest site center is 47.570364 N, 52.717286 W (row 531, column 3470). HT nearest center is 47.636600 N, 52.715204 W (row 106, column 694): these are different footprints. The shift calculation explicitly assumes the coarse nearest HT applies to the CMI/ACM apparent point. [Comparison code](comparison.py) intersects the apparent-pixel-to-satellite ray with constant geodetic height using an iterative ellipsoid coordinate conversion. It reports local east/north displacements of the corrected cloud subpoint (southwest here), without conflating that vector with the assumed eastward observer ray. Observer ranges remain flat 10-degree sensitivity examples, not Jupiter ephemerides or cloud-base intersections. No measured HT error bar is available.

**The chosen windows show high cloud at the sampled locations.** Retrieved high tops and cold C13 values support high cloud at these sampled locations; hidden low cloud and fog remain unknown. DQF good means native retrieval quality, not calibrated observing confidence. ACM categorical mask values retain probably-clear/probably-cloudy semantics; bad or missing quality becomes unknown. The grid is a small local sample, not a regional clear-sky claim. No visible channel or clear independent coast landmark was retained, so no measured coast registration is claimed. Projection round-trip agreement is functional evidence only.

Independent post-hoc station context is documented in the [M4 observations report](https://github.com/TusharSariya/advancedWeather/blob/64d9031dc92a75d57b68c0215d0813fa8742a46a/docs/experiments/m4/observations/README.md): station 8403505 at 47.62 N, 52.75 W reports 24.1 km visibility and -2.5 C at December 21 23:30 LST = December 22 03:00 UTC. Its blank flags are not independent instrument QC. This provides nearby context against assuming station fog; it neither establishes marine fog absence nor cloud-base conditions at the reference site. Archive receipt was after the scan; no historical trip availability is claimed. Attribution: Environment and Climate Change Canada. No station payload was read or copied by this worker.

Reproduce native decoding offline on this host: `python3 -B docs/experiments/24-native-scenes/decode.py` (JSON to stdout; requires retained unexpired cache and `/opt/homebrew/lib/libnetcdf.dylib`). Reproduce comparisons with `python3 -B docs/experiments/24-native-scenes/comparison.py`. Twelve tests pass with `python3 -B -m unittest discover -s docs/experiments/24-native-scenes -v`; the checked-in derived artifacts can be tested without native payloads. Unknown/missing/failed retrieval tests and 11.34-km flat diagnostic pass. Native scene IDs, quality, time and high-cloud comparisons are evidenced. Independent fog confirmation, coast registration and observing confidence were not measured. These are limitations of interpretation and optional future research under the revised scope.

## Earlier planning and acquisition record

The following is a historical record of pre-capture limitations and the earlier bounded plan. Its missing-input statements and release gates describe that earlier stage. The accepted provider-data checks above govern current scope and evidence.

Checked 2026-12-22. **Partial: all three real-scene gates remain open.**
The [M3 diagnostic](../24-satellite-alignment/README.md) and its height/shift table
remain unchanged. No native input was available in this checkout. No provider
data requests, cloud commands or paid operations were performed by this worker.

[Navigation](navigation.py) implements the ABI sweep-x ellipsoid ray intersection,
using required CF projection parameters rather than spherical constants. It returns
geodetic degrees and rejects invalid metadata; off-disk rays yield no coordinates.
The [NOAA navigation reference](https://www.star.nesdis.noaa.gov/atmospheric-composition-training/satellite_data_goes_imager_projection.php)
is the equation source. This is implemented native mathematics, not measured native
navigation evidence. Input x/y must already be decoded to radians, including scale,
offset and fill handling. Read axes, height, origin and sweep from each source file.
Keep original row/column indices and grid spacing. No reprojection is performed.

Run `python3 -B -m unittest discover -s docs/experiments/24-native-scenes -v`.
Five tests pass: nadir, independent ECEF forward construction at 47.56 N/52.71 W,
off-disk/nonfinite/invalid metadata, failed retrieval and quality handling, and
11.342563639 km flat range at 10 degrees/2 km with zero range at zenith. These
are synthetic functional tests, not coastline registration or field validation.
Quality tests require a caller-provided product-specific good-quality set; missing
quality cannot become clear. High cloud leaves lower layers unknown.

| Required scene | Proposed heights km | Native identity/time/DQF | Coast/image quality | Independent context |
|---|---|---|---|---|
| Day low cloud | 0.5, 1, 2 | Missing | Pending | Missing |
| Night fog candidate | 0.1, 0.5, 1 | Missing | Pending | Fog unverified |
| High cloud | 6, 10, 14 | Missing | Pending | Hidden low cloud unknown |

The existing M3 shifts are spherical sensitivity examples; they are not relabelled
as native shifts here. Satellite parallax and observer layer intersections remain
separate vectors. Native parallax, observed footprint, image inspection and
coastal registration require the actual scenes and are not satisfied by the tests.
No gridded observation mask or UTC scene is fabricated. The M3 synthetic handoff
remains an example only. #25 must not interpret these unknowns as clear or failed.

## Documented anonymous route and bounded manual plan

[NOAA NODD](https://www.noaa.gov/nodd/datasets) describes free, full, open access
to original NOAA data. The [NOAA beginner guide](https://ospo.noaa.gov/resources/documents/PDFs/Beginners_Guide_to_GOES-R_Series_Data.pdf)
documents Google Storage API access without an account. NCEI's
[GOES cloud-height catalogue](https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc%3AC01505%3Bview%3Diso)
identifies `gcp-public-data-goes-19` (search index evidence; the direct catalogue
renderer returned an invalid-id error during this check).
[Google public datasets](https://docs.cloud.google.com/storage/docs/public-datasets)
documents free access, and [anonymous API links](https://docs.cloud.google.com/storage/docs/access-public-data)
use `https://storage.googleapis.com/BUCKET/OBJECT`. These establish a public
no-account route, not verified availability of any particular scene. Attribute
NOAA for derived coordinates/plots and retain product caveats. No portal RGB
rights are inferred from this route.

Only the orchestrator may execute a separately authorized manual capture. Freeze
three candidate GOES-19 UTC scan windows before requests: one day, one night and
one high-cloud candidate. Do not claim cloud type until inspected. For each window,
list narrowly bounded full-disk product prefixes for CMIPF (C13, plus C02 daytime
or C07 nighttime), ACMF and ACHAF. Choose at most four objects per window, preserving
matching scan intervals. Stop if dates, products or matching scans cannot be found;
do not broaden the campaign. Download via anonymous HTTPS API links only, with no
credentials, cookies, billing project, userProject, SDK or cloud commands.

Hard global limits: at most 32 HTTPS requests including listings and failed calls,
256 MiB received including metadata, and 180 seconds elapsed from first request.
Use at most 12 narrow listings and 12 object GETs; no retries, redirects or pagination.
Before each GET reserve its listed object size against remaining bytes; reject
unknown or excessive sizes. Enforce a streaming byte limit and deadline as well.
Stop on authentication, Requester Pays, charge requirements, permission errors,
rights ambiguity, missing metadata, or any exhausted bound. These are ceilings,
not promises that three useful scenes fit. No recurring collection or spend.

Record exact object URI, bytes, retrieval UTC, scan start/end, creation time,
platform/instrument, product/version, projection metadata, decoded quality meanings
and content checksum in a local receipt. First receipt is not historical availability.
Inspect clear coastline against independent geography and report residuals in native
pixels and kilometres with landmark selection uncertainty. Preserve native masks;
nearest-neighbour only for displayed categorical reprojection. Retain the whole
scan interval when local pixel time is unavailable. Cloud height alone establishes
neither base nor opacity. Independent fog/station evidence and coastline sources
outside this bounded route remain separately gated; if absent, report unknown.

All three observed comparisons, calibrated confidence, native height shifts and
independent evidence remain pending. This report does not close #403 or #24.

## Executable root-only discovery (follow-up)

[Capture CLI](capture.py) uses the shared #458 SQLite cache and #457 ledger,
with one durable product session, fixed 2026 day-of-year 355/16, 356/03 and
355/20 prefixes (December 21 16Z, December 22 03Z, December 21 20Z).
The [Google objects.list API](https://docs.cloud.google.com/storage/docs/json_api/v1/objects/list)
supplies JSON names, byte sizes and generations. Queries are assembled exclusively
from nine immutable prefixes and `maxResults=100`, with `fields=nextPageToken,items(name,size,generation,md5Hash)`; pagination fails closed. Each prefix includes the exact product/channel and scan-start year/day/hour. Empty listings and mismatched hours fail closed.
CMIPF selection permits C13 only. Optional channels are deliberately omitted to
preserve budget for ACMF and ACHAF. Earliest lexicographic object per product/hour
is selected; actual scan intervals still require comparison after decoding.

Only the root may run, after reviewing the exact committed revision:
`python3 -B docs/experiments/24-native-scenes/capture.py --execute-root-approved`.
There is no ledger bootstrap or reset. The common ledger session is 24 requests,
256 MiB, 180 seconds; nine listings and up to nine objects are intended. Metadata
has a 1 MiB ceiling per listing, objects require exact listed Content-Length, and
oversize candidates stop the session. Redirects, encoded/ambiguous headers, partial
bodies and errors stop admission. No credentials, cookies, proxies or retries.
Data and listing receipts go into the campaign cache, not Git. Retention is 30 days.
Cache-key dates are fixed discovery bookkeeping timestamps, **not native scan
validity or availability evidence**. GET requests pin the listed generation and verify the returned bytes against the listed base64 MD5 before cache commit. Cached reuse also verifies that digest. The immutable object path and generation
identify data; decode actual scan times before scientific use. Fake tests use
isolated temporary stores and do not touch campaign state.

Local decoding dependency inspection found none of `netCDF4`, `h5netcdf`, `xarray`,
`numpy` or `scipy` in the current Python environment. No installation was attempted.
After capture, use an already available approved environment with netCDF4 to read
cached bytes using `netCDF4.Dataset('scene', memory=payload)`; obtain projection
attributes, decoded x/y, CMI or ACM/HT values, fill masks, DQF flags, platform_ID,
time_coverage_start/end, date_created and processing lineage. Pass only finite,
unmasked decoded scan coordinates to `navigate`. Join products by actual scan
interval and retain unknown where products disagree or are missing. Do not produce
scene masks until this dependency and metadata check succeeds. This is a documented
decode procedure, not evidence that any cached native payload has been decoded.

Follow-up environment note: the orchestrator identified `/opt/homebrew/bin/ncdump` and `libnetcdf.dylib` for a future local decode. Python-module absence therefore does not establish that native decoding is impossible. No scene has yet been decoded here. Ten offline tests pass, including empty/wrong-hour rejection and generation-pinned digest success/failure.
