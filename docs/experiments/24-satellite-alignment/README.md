# Satellite alignment diagnostic (#24)

Research checked 2026-12-22. **Partial result: real-scene acceptance remains pending.** This report supplies an offline geometry/quality diagnostic for #25 and #6, not measured satellite alignment, fog identification or forecast skill. No real scene identifiers, observed cloud heights, station matches or coastline registration are claimed.

## Evidence and access decision

The retained [source audit](../source-goes/availability.md) identifies anonymous native data and unresolved portal rights/quotas. Its [native contract](../source-goes/s3/README.md) contains synthetic examples, not observations. No retained native scene was found. The current bounded research consulted NOAA documentation using web search; it made **zero direct data requests, zero downloaded data bytes, zero retries and no paid requests**. The optional 12-request/32-MiB/180-second data session was not started. No credentials, accounts or cloud resources were used.

[NOAA Satellite Maps guidance](https://www.nesdis.noaa.gov/imagery/interactive-maps/how-use-the-interactive-satellite-maps) permits publication of its imagery with NOAA attribution. This does not establish a free, rights-cleared native ABI endpoint with DQF, cloud height and full scan metadata. [STAR](https://star.nesdis.noaa.gov/goes/) explicitly describes its viewer as informational; rendered RGB cannot substitute for native quality fields. Rather than infer rights or metadata for a different route, native retrieval remains held. This is an access-evidence gap, not a claim that NOAA native observations are unavailable. Shared source inventory is unchanged within this report-only assignment.

## Geometry and future native processing contract

NOAA's [fixed-grid navigation guide](https://www.star.nesdis.noaa.gov/atmospheric-composition-training/satellite_data_goes_imager_projection.php) defines ABI scan angles relative to its geostationary perspective. The [product guide, volume 5](https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf) documents the navigation parameters. Future processing must read semi-major/minor axes, perspective height, projection-origin longitude and sweep axis from each file; derive ellipsoidal ray intersections from x/y angles; mask off-disk rays; retain original indices and coordinate spacing. Never assume spherical diagnostic parameters are native metadata. Do not report nominal nadir resolution as the Newfoundland footprint. Avoid resampling for classification; any display reprojection must preserve unknown pixels with nearest-neighbour masks and document interpolation separately.

Retain satellite identifier, instrument, processing/version lineage, source URI, scan start/end, creation time, actual first receipt, valid interval, DQF meanings and missing/fill values independently. Receipt cannot be reconstructed from filename creation time. [NOAA's scan guide](https://goes-r.noaa.gov/users/docs/PUG-GRB-vol4.pdf) describes Mode 6 full-disk cadence; cadence is not the actual local pixel time. With only scan interval, propagate that interval as timing uncertainty. Inspect clear coastline landmarks against independent public geography before accepting registration. That check is pending, as are actual pixel footprint and scene-specific satellite identity checks.

The local diagnostic deliberately uses a sphere of radius 6371 km and satellite geocentric distance 42164.16 km at longitude -75 degrees, with site 47.56 N, 52.71 W. It intersects the satellite-to-apparent-surface-pixel ray with a sphere of radius R+h, then reports ground arc distance from apparent pixel to physical cloud subpoint. This correction points toward the satellite; apparent displacement points away. It is separate from the observer's flat layer intersection h/tan(elevation), along the target bearing. No subtraction of scalar shifts on unrelated bearings is valid. A real implementation must use vector positions and ellipsoidal geometry, especially near the limb or low target elevations.

## Three proposed comparisons

[diagnostic.json](diagnostic.json) retains the reproducible height/shift table, satellite viewing zenith, overhead site, target range and synthetic grid/sector output. All target bearings are an assumed eastward 90 degrees and elevation 10 degrees; they do not represent Jupiter ephemerides. The overhead reference has zero observer horizontal range. Each parallax correction applies to the same apparent overhead pixel, while the target range follows its own bearing.

| Scene requirement | Assumed heights, km | Actual evidence status |
|---|---|---|
| Daytime low cloud | 0.5, 1, 2 | No scene acquired; class unknown |
| Night marine fog/low stratus candidate | 0.1, 0.5, 1 | No scene acquired; fog unverified |
| High cloud | 6, 10, 14 | No scene acquired; lower layers unknown |

The JSON timestamp is explicitly synthetic. The one-cell grid and angular sector are an interface example only, not a measured mask. Confidence is unmeasured, not a calibrated percentage. Heights are scenario assumptions, not retrievals. Cloud top cannot establish base, opacity, or visibility of a star; high cloud may conceal low cloud, and night fog requires independent corroboration. No station observations were retrieved. No pixel shifts are given because native pixel spacing is absent.

## Verification and acceptance

Run `python3 -B docs/experiments/24-satellite-alignment/check.py` from the repository root. It uses only Python's standard library, makes no network calls, and checks that generated output matches the retained JSON. Expected output starts `PASS geometry`.

- Three real scenes with identifiers, shifts and independent context: **pending**, blocked on native retrieval and validation. The three synthetic sensitivity groups do not satisfy this check.
- Flat diagnostic at 10 degrees and 2 km: **passes**, 11.3425636 km; zenith displacement tends to zero. Satellite correction also vanishes at zero height and at nadir and increases with assumed cloud height at this site.
- Failed retrieval, invalid pixel, missing quality and high cloud over possible low cloud: **passes as synthetic quality logic**. Missing quality never produces clear. The fixture's DQF=0 convention is not asserted to apply to every ABI product; decode the specific native flag definitions first.

The next handoff must supply three rights-cleared native scenes, cloud-top uncertainty and independent station/coastline evidence, then replace diagnostic spheres with metadata-driven ellipsoidal navigation. Keep #24 open. Cloud motion, advection and measured prediction performance remain #25 work and were not attempted here.
