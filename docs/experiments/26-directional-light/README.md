# Directional lighting source experiment (#26)

2026-12-22. Synthetic experiment only; no measured sky brightness or site ranking.
The supplied issue had no machine-readable example, so this report supplies an
explicit fixture. Handoff to #27 and parent #7 remains a proposed source-term
contract, not a calibrated propagation model.

## Evidence and source plan

Existing [landscape research](../../research/landscape.md) and
[inventory](../../research/sources.csv) were reviewed without changing their
2026-12-20/21 audit dates. They identify NASA Black Marble V2 daily VNP46A2 /
VJ146A2, monthly/yearly baseline candidates, and EOG annual/monthly products.
The [source intake](../../data-sources/README.md) requirements still apply.
No provider was added or changed. No live provider request, sample download,
credential, spend or redistribution occurred: sample requests 0, bytes 0,
session seconds 0. Exact-product rights and cost are unverified, so real-data
collection is held rather than inferred from general open-data availability.

Primary references for a future intake are the
[NASA V2 guide](https://ladsweb.modaps.eosdis.nasa.gov/api/v2/content/archives/Document%20Archive/Science%20Data%20Product%20Documentation/Black-Marble_v2.0_UG_2024.pdf)
and [EOG specifications](https://eogdata.mines.edu/products/vnl/).
These were referenced through the existing audit, not freshly retrieved here.
Do not interpret the documentation version as verification of any raster version.
The proposed stable baseline is the 2025 annual composite; compare the latest
complete 2026 monthly window available at the decision time, with a same-month
2025 control to separate seasonality. This selection is pending availability,
coverage and exact version verification for each provider. Compare within a
provider first: different corrections and filters preclude simple cross-product
subtraction.

Required real-pixel metadata: product/version, asset identifier, retrieval UTC,
release UTC, first observed availability UTC, composite start/end or valid UTC,
native units and scale/offset, cell footprint area, fill/saturation, cloud and snow
flags, gap-fill flag and original last-good-observation date/age, coverage counts
and filtering version. The expected radiance unit is nW cm^-2 sr^-1, subject to
exact asset verification. Never guess raw QA bit encodings; decode against that
version's guide. If a field is absent, mark unknown, not clear. Cloud/fill/snow/
saturated cells are excluded but retained in provenance. Gap-filled cells retain
age and should be sensitivity-tested separately; coverage counts are not age.
Transient vessel detections are excluded from the stable land-source sum and
retained as a separate uncertain class. A missing or stale input is not darkness.

## Offline example and directional table

Run from repository root:

```sh
python3 -B docs/experiments/26-directional-light/check.py
```

The command writes [direction-distance.csv](direction-distance.csv) deterministically.
[check.py](check.py) contains every synthetic source, its two window values, masks,
area and geography. Baseline/recent are scenario names, not retrieved dates or
2025/2026 observations. Native unit, retrieval date and provider version for this
fixture are respectively arbitrary radiance-like units, not applicable, and
synthetic-v1. No raw provider payload is committed.

Rounded public-area reference positions are coastal Cape Spear vicinity
(47.52 N, 52.62 W) and inland Avalon vicinity (47.36 N, 53.28 W). They are not
surveyed setup points, private locations, access approvals or terrain claims.
Synthetic sources are positioned relative to the coastal point and reused at the
inland point. The north-facing sector represents a settlement-facing scenario;
the east-facing sector represents an away-facing scenario. Their synthetic
brightness must not be attributed to real settlements.

The CSV is the labelled polar-equivalent table: clockwise true bearings N=0,
E=90, S=180, W=270, each with a 90-degree sector and 0–10, 10–50, 50–100 km bands.
Half-open sectors use signed wrapped angular differences in [-45,45); distances
use [lower,upper). Spherical great-circle distance and initial bearing use radius
6371.0088 km. This is an approximation to ellipsoidal geodesics. Point sources
at cell centroids are sufficient only for the synthetic fixture. Real footprints
crossing sectors must be split by overlap area, and geographic raster area must
account for latitude; do not count equally sized angular pixels equally.

The source-area proxy sums radiance-like value times cell area (arbitrary units
km²), with no inverse-distance law or atmospheric attenuation. It is neither
radiant flux nor observed sky brightness. Distance remains an independent axis
for a later physical model. No conversion to Bortle class, limiting magnitude or
success percentage is made.

| Site / synthetic window | N | E | S | W |
|---|---:|---:|---:|---:|
| Coastal baseline | 16.40 | 0.20 | 0 | 0 |
| Coastal recent | 14.64 | 0.30 | 0 | 0 |
| Inland baseline | 0 | 16.60 | 0 | 0 |
| Inland recent | 0 | 14.94 | 0 | 0 |

Zeros mean no included synthetic source in that bin, not verified darkness.
Coastal N exceeds E in both windows. At the inland point the same source map
moves into E; it does not establish that inland viewing is better or worse.
No real-world time-window robustness has been demonstrated.

## Terrain, local lamps and unknowns

Compare open terrain with a hypothetical inland ridge and a hypothetical nearby
opaque screen at the coast. No DSM or horizon was retrieved. Both scenarios keep
the satellite source-area table unchanged: shielding direct line of sight does
not remove upward emission or scattered skyglow. `glare(False)` and `glare(True)`
represent a known synthetic local lamp changing direct glare from relative 1 to
0, while scattered contribution stays unknown. This binary scenario ignores
partial transmission, vegetation, reflection and atmospheric scattering. It is
not a physical estimate of ridge attenuation. Thus the table differences survive
the terrain assumption by construction; the observer outcome remains unresolved.

Local lamps and headlights are independent observations with timestamp, bearing,
angular extent, observed intensity/unit, obstruction state, confidence and
instrument provenance. Every exported row here has `local_lamps=unknown` and
`ground_state=no-ground-measurement`. Unknown lamps remain unknown even in the
blocked scenario. Transient lamps need observation intervals, not annual means.

## Checks, limitations and handoff

Expected output is PASS plus the four totals above. Assertions verify a 359-degree
light enters the sector spanning north, great-circle geometry, half-open north
boundary exclusion, preservation of gap age 17 days, snow exclusion provenance,
unknown lamps, blocked direct glare without zero scattered light, and conservation
of all valid source-area terms across disjoint bins for both sites/windows.
Masked snow (value 100), saturated (999), and transient cells are deliberate
failure fixtures: none may contaminate the included totals. Only valid and
gap-filled masks contribute. This verifies fixture behaviour, not provider QA
parsing. No field samples, held-out dates, calibration or forecast skill exist.

For #27 use the CSV with this document's units, scenario and provenance caveats;
source IDs resolve to the inline fixture. Do not consume it as real VIIRS data.
A production export must add the real metadata listed above and per-direction
uncertainty, without inventing distributions from these arbitrary values.

Ground work still needed: calibrated directional sky photometry (including target
altitude), simultaneous weather/aerosol/cloud/snow context, local lamp and headlight
survey, sky panorama and validated horizon, instrument spectral response and dark
adaptation where relevant. Camera, visual and telescope outcomes require separate
validation. Replay must reject any source whose actual availability is later than
the UTC decision time; this fixture does not implement historical replay.
Display local time with America/St_Johns only after UTC joins.

Acceptance status: directional/window/site comparison, north-wrap, glare, age,
unknown-lamp and snow cases demonstrated synthetically. Real coverage, real masks,
terrain and time-window robustness remain pending. No closure of the parent or
claim of measured source coverage is warranted.
