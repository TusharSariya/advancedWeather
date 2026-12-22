# Native navigation follow-up (#403)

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
