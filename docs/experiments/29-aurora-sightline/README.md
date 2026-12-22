# Aurora sightlines: synthetic geometry, unknown optical skill

Issue #29, handoff to #8. Reviewed 2026-12-22. This offline example demonstrates geometry and conservative evidence handling; it does not predict local detection probability. No optical observations or forecast payloads were collected. Public documentation was consulted only for emission-height assumptions. No provider, archive or shared contract is changed.

Run from the repository root:

```sh
python3 -B docs/experiments/29-aurora-sightline/proof.py
git diff --check
```

## Geometry and sensitivity

The [executable example](proof.py) places an invented observer at geographic 48° N, 53° W, zero surface height on a 6371 km sphere. Longitude is east-positive. Emissions are discrete points at geographic (55, −53), (48, −53) and (43, −53); these are representative samples, not a measured oval. Subtract observer Earth-centred Cartesian position from emission position, rotate into local east/north/up, and compute azimuth clockwise from true north and elevation with atan2(up, horizontal range). Zenith azimuth is undefined. Refraction, extinction, ellipsoidal shape and observer elevation are omitted. Below-zero elevation is Earth-occulted for this surface observer.

110 km represents lower green emission and 250 km higher red emission, consistent with [NASA's altitude summary](https://science.nasa.gov/sun/auroras/) (reviewed 2026-12-22: green roughly 100–200 km, red above 200 km). These are alternative point heights, not a vertical brightness distribution or guaranteed spectral identification. No emission extent, pixel solid angle or radiance is inferred. A resolved curtain requires sampling its extent and carrying altitude uncertainty; a single point cannot classify an entire arc.

Magnetic latitude/longitude and magnetic local time are not geographic coordinates. The fixture rejects magnetic inputs: an actual oval adapter must document the field model, epoch, altitude and magnetic-to-geographic transformation before use. No magnetic transformation is implemented or implied by relabelling an input grid.

| Direction | Height km | True azimuth | Elevation | Terrain result | Overhead-only baseline |
|---|---:|---:|---:|---|---|
| North | 110 | 0° | 4.47° | blocked | excluded |
| North | 250 | 0° | 13.96° | eligible | excluded |
| Zenith | 110 | undefined | 90° | eligible | eligible |
| Zenith | 250 | undefined | 90° | eligible | eligible |
| South | 110 | 180° | 8.59° | eligible | excluded |
| South | 250 | 180° | 21.28° | eligible | excluded |

Expected and observed match all six rows. Floating-point output may print north as 360.00°. Synthetic north ridge bounds are 8–10°; south bounds are 0–2°. Values within the bounds remain unknown. Missing horizon coverage remains unknown even at high elevation. The overhead-only comparator is explicitly an invented elevation ≥80° rule: it misses the eligible distant samples, but neither method is being scored against real optical truth.

## Directional conditions and independent outcomes

Apply horizon, cloud and background to each direction, not to the entire sky. The default example assumes clear cloud, dark sky and known continuous 600-second validity, solely to exercise the interface. A north-sector uncertain cloud returns limited guidance while the clear overhead sector stays a candidate. Opaque cloud excludes that sector. Background is a supplied directional classification combining twilight, lunar scattering and artificial light: bright excludes, unknown limits, dark allows a candidate. No threshold, Moon scattering model or radiometric classifier is calibrated here. In a real adapter retain Sun depression, Moon altitude/phase/separation, measured directional sky radiance and artificial-light uncertainty before assigning this classification.

Chosen goal: 600 continuous seconds, same window 2027-01-10 21:30–21:40 UTC (18:00–18:10 America/St_Johns) for both methods. Visual scenario assumes 20 minutes of dark adaptation and unobstructed unaided vision. Camera scenario assumes a fixed 24 mm lens at f/2, ISO 1600, repeated 10-second exposures with no gaps for that window. These settings are illustrative, not a sensitivity model. A positive camera label is supplied optical evidence for that method only; the independent visual call remains unknown. A supplied negative is an explicit observation, never absence of citizen reports. Short evidence duration, missing confirmation, reports outside the instrument footprint or observation period all return unknown.

The script deliberately separates retrospective optical labels from prospective guidance. An observed positive does not refresh an expired forecast. Even under clear skies, expired timing returns limited guidance. An instantaneous OVATION target has unknown duration coverage and cannot satisfy the 600-second goal. Geometry alone yields unknown visual and photographic outcomes. Telescope detection is unmodelled and unknown.

## Validation status and dependencies

| Evidence | Count | Dates / storm split | What it supports |
|---|---:|---|---|
| Synthetic directions × heights | 6 | invented 2027-01-10, no storm | projection and terrain assertions |
| Independently matched optical events here | 0 | none | no empirical score |
| Held-out storms here | 0 | none | no method-level performance estimate |
| Regional citizen report from prior audit | 1 | see retained audit; not matched here | insufficient local-frequency evidence |

Negative checks cover magnetic coordinates, invalid latitude/nonfinite height, Earth occultation, uncertain/missing horizon, camera-only positive, absent optical evidence, expired timing, instant validity, unknown/opaque cloud, bright/unknown background, insufficient duration, footprint and period mismatch, and explicit negative evidence. Passing assertions are fixture results only.

[#28](../28-aurora-lead/README.md) supplies timing and coverage semantics; its expired long-trip and instantaneous-target limitations are preserved. [#16 archive proof](../16-snapshot-time/README.md) supplies immutable availability/replay rules for the #2 dependency; actual historical snapshot manifests are absent here. [#3 geometry](../3-target-windows/README.md) supplies UTC/local and continuous-duration conventions; this toy uses an already continuous supplied interval rather than interpolating sparse samples. [#4 horizon integration](../4-horizon-integration/README.md) supplies true-bearing, airless bounds and unknown-sector semantics; local measured masks are still missing. [Citizen-report audit](../source-aurorasaurus/README.md) and [optical archive audit](../source-srs/README.md) remain source evidence, not matched storm observations.

Before calibration, obtain permitted time-synchronized optical images with instrument response, exposure, sky calibration and usable footprint; independent visual reports with adaptation and explicit observing periods; cloud and directional background measurements; measured horizon uncertainty; dated emission coordinates/heights; and archived forecast release/receipt/validity. Preserve storm IDs and reserve whole storms before fitting thresholds, then report sample counts, event dates and errors separately for visual and camera methods against the overhead-only baseline. With zero matched storms here, sensitivity, false alarms, calibration, local frequency and trip utility are all unsupported. Missing measurements and source availability keep real-world acceptance and the combined #8 field test open. No NOAA intensity, magnetic index or missing report is converted into a probability.
