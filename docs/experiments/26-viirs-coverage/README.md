# VIIRS real-product verification (#404)

## 2026-12-22 public-documentation recheck

Real-product acceptance remains **pending**. No qualifying anonymous, free route
with dated assets and native quality/age coverage for both sites and windows was
verified. This is a bounded documentation finding, not proof that no such route
exists. Data requests: 0; downloaded raster bytes: 0; cloud calls: 0; spend: $0.
Public documentation was read; no account, token or provider data was accessed.

The issue's proposed report directory did not exist at base 763e343. Earlier
[M3 evidence](../26-directional-light/README.md), its
[direction-distance table](../26-directional-light/direction-distance.csv) and
[offline checks](../26-directional-light/check.py) remain intact. This new entry
point adds the verification result without changing that historical evidence.

### Rights and access

[NASA's LAADS policy](https://modaps.modaps.eosdis.nasa.gov/services/faq/LAADS_Data-Use_Citation_Policies.pdf)
permits free use and redistribution of data and requests attribution. This does
not imply anonymous transport: the [current API quick start](https://ladsweb.modaps.eosdis.nasa.gov/tools-and-services/api-v2/quick-start-guide/)
requires a website login or download token for all data downloads. Thus the
LAADS route fails the anonymous-access requirement before asset selection.
No alternative cloud route was exercised.

[EOG's registration documentation](https://eogdata.mines.edu/products/register/)
requires a verified-email account and describes a fee for programmatic global
data access. Its [licence notice](https://eogdata.mines.edu/files/EOG_products_CC_License.pdf)
identifies open products under CC BY 4.0 with attribution obligations; the
[VNL page](https://eogdata.mines.edu/products/vnl/) says many, not all, products
have that licence. Exact asset rights must still be checked. Monthly radiance
requires cloud-free coverage counts: zero radiance alone does not prove darkness.
Counts are not a last-good-observation age. Neither route qualifies for an
anonymous retrieval plan under the current bounds; no #458 data budget is used.

### Native-product checks, not native-payload validation

The [Collection 2 guide, tables 8–10](https://landweb.modaps.eosdis.nasa.gov/data/userguide/BlackMarbleUserGuide_Collection2.0_20241203.pdf)
documents daily VNP46A2 age, snow and quality layers. Retain raw values before
masking. The adjacent check tests a documentation-derived rejection policy:
quality 0 only; snow 0 only; age 0–254 retained, 255 unknown; cloud-mask fill
65535 unknown; confidence bits 6–7 must indicate confidently clear. These are
conservative experiment rules, not a complete provider decoder. Other cloud
bits and native file attributes still require inspection. Collection 2 quality
codes 1–5 are poor-quality cases; do not reuse Collection 1 interpretations.
Monthly/yearly products expose composite quality and observation counts, not
the daily last-good age field. A daily age cannot be invented for a composite.

Saturation, vessels and local glare need separate evidence. A2 quality flags
must not be treated as a complete vessel or saturation mask. Direct shielding
does not imply disappearance of scattered light. Unknown lamps and absent
ground measurements remain unknown.

### Acceptance and handoff

| Required evidence | Result |
|---|---|
| Two sites, two bearings and two dated windows | Pending native assets; no measured comparison |
| Direction-by-distance table and terrain sensitivity | M3 synthetic table only; no real robustness claim |
| North wrap and blocked local glare | Existing offline fixture only |
| Native gap age and snow retention | Documentation policy checked; raster decoding pending |
| Actual product identifiers, release and receipt UTC | Unknown; no fabricated granule identifiers |
| Ground photometry and uncertainty | No ground measurements; no calibrated percentages |

Retain M3 public coastal/inland reference areas and its proposed 2025 annual,
recent complete 2026 monthly and same-month 2025 control as candidate design,
not verified coverage. The two-town requirement is not demonstrated by those
area labels. Before collection, identify exact public town areas, dated assets,
licence, anonymous transport, QA/age preservation and bounded request/byte costs
for root review. No acquisition plan is executable from this report. Receipt
and valid UTC must remain distinct; display times use America/St_Johns.

Run `python3 -B docs/experiments/26-viirs-coverage/check.py` from the root.
Passing means documentation-policy checks pass, never that #404's real-product
acceptance is satisfied. Downstream #27 and #7 must retain that distinction.

## Earth Engine route preparation, 22 December 2026

The authenticated Earth Engine route is now approved for root-controlled access.
The earlier anonymous-only finding remains historical. No worker provider call
or spending occurred in this revision. Existing project access, cost and exact
asset metadata are still required before root acquisition.

The [daily catalogue](https://developers.google.com/earth-engine/datasets/catalog/NASA_VIIRS_002_VNP46A2)
identifies the corrected and gap-filled radiance, retrieval age, snow and quality
bands. Retain every band's mask. Its quality descriptions differ from the
Collection 2 guide used above. Preserve codes pending native metadata review.
The catalogue alone does not establish scaling or the affine pixel transform.

The [monthly catalogue](https://developers.google.com/earth-engine/datasets/catalog/NOAA_VIIRS_DNB_MONTHLY_V1_VCMCFG)
provides radiance and cloud-free counts. Its transient lights can include boats,
fires and aurora. The [annual catalogue](https://developers.google.com/earth-engine/datasets/catalog/NOAA_VIIRS_DNB_ANNUAL_V22)
adds filtered composites and coverage. Neither composite supplies daily retrieval
age. Use native metadata for identity, dates and projection before sampling.

Candidate comparisons use August 2025 and August 2026 monthly products,
2023 and 2024 annual products, and August 1 in 2025 and 2026 daily products.
These dates are proposals within documented archive spans. Exact image IDs
remain undiscovered. Do not manufacture suffixes or substitute another date
silently. Retrieve bounded collection metadata first. Select a 0.04-degree box
centred on each public anchor, preserving native pixels, coordinates, affine
transform and masks. Those small boxes support local directional tests but do
not establish a regional horizon lighting model. Missing pixels must remain in
the denominator as unknown coverage.

[earth_engine.py](earth_engine.py) records collections and bands and supplies
network-free native-value inspection and bearing helpers. Composite usability
requires positive coverage and all required bands. Daily interpretations remain
pending metadata. Tests preserve a 17-day age with snow, exclude fill age 255,
keep masked retrieval age unknown, distinguish zero radiance with and without
coverage, and exercise the north seam and invalid coordinates.

Run `python3 -B -m unittest discover -s docs/experiments/26-viirs-coverage -p 'test_*.py'`.
Three tests pass with invented cells. The earlier `check.py` remains a historical
conservative policy test. No real raster has been decoded for this revision.
Two-site/date comparisons, terrain sensitivity, native age checks and the
lighting UI remain open for the root capture and #471 handoff.

## Retained Earth Engine samples

Root subsequently supplied 24 retained 49 × 49 crops and 12 metadata responses.
Read-only verification matched all payload and metadata integrity checks, rights,
expiry, band order and per-band masks. Each crop retains 2,401 native cells at
15 arc-second spacing around its public anchor. Native EPSG:4326 transforms
locate the centres. The earlier 0.04-degree proposal was superseded by the
operator's 49-cell crop. Collection date is distinct from receipt and release.

Run `python -B docs/experiments/26-viirs-coverage/retained.py` with the existing
NumPy environment and permitted local cache. The script has no network path and
opens SQLite read-only. It prints every crop's native identity, valid and excluded
counts, four 60-degree sectors, daily age range and snow count. No payload is
committed. Native masks precede any analysis. The conservative daily selection
requires quality code 0, snow 0 and confidently clear cloud bits. This application
filter does not declare every other code a failed observation.

Annual `NOAA/VIIRS/DNB/ANNUAL_V22/20230101` and `/20240101` supply
`median_masked` radiance in nW/sr/cm². Both crops have 2,401 eligible cells.
East and west sectors are centred at 90° and 270°, each with half-width 30°.

| Site | Year | East mean | West mean | East count | West count |
|---|---|---|---|---|---|
| St. John’s | 2023 | 1.763813 | 16.231698 | 241 | 227 |
| St. John’s | 2024 | 1.522777 | 16.367661 | 241 | 227 |
| Whitbourne | 2023 | 0.450441 | 0.013079 | 234 | 234 |
| Whitbourne | 2024 | 0.462532 | 0.022174 | 234 | 234 |

The directional ordering persists across these annual windows. These are
unweighted means of upward radiance within finite crops. They do not model
terrain attenuation, scattered light, lamp glare or observed sky brightness.
Terrain sensitivity remains unavailable because no aligned obstruction field
accompanies these crops. A shielded lamp cannot imply zero scattered light.

Monthly January, April and August 2025 and 2026 retain `avg_rad` and `cf_cvg`.
Both August 2026 crops have zero eligible coverage and all sector means stay
unknown. April 2026 has 1,436 eligible cells at St. John’s and 2,080 at Whitbourne.
Composite counts never become a daily retrieval age.

Daily `NASA/VIIRS/002/VNP46A2/2026_01_01` has 758 snow-flagged cells near
St. John’s and 1,296 near Whitbourne. The conservative selection retains 968
and 280 cells respectively. Their retrieval-age ranges are 0–11 and 0–3 days.
The August 2026 St. John’s crop retains ages through 17 days, even though only
one cell passes the full selection. January and August 2025 and August 2026
have sparse or absent directional coverage. Masks and gap ages are retained
without promoting the product date to a fresh observation date.

Native capture and two-site/year directional comparison now have real evidence.
The north seam and missing-band cases pass offline fixtures. Further lighting
integration belongs to #471. Native terrain sensitivity remains open in #404.
No worker acquisition, credentials, provider calls or spending occurred.

## Coarse horizon sensitivity

The retained check now joins the [two PVGIS profiles](../21-horizon-mask/coarse-profiles.json)
at the identical coordinates. It reuses their checked conversion from
south-centred azimuth to clockwise true north and circular interpolation of
7.5-degree brackets. The nominal coarse terrain resolution is 90 m. Nearby
obstructions and observer-height compatibility remain unknown.

For an explicit sensitivity scenario, assign every eligible cell a hypothetical
ray elevation of 0°, 2° or 5°. These are scenario angles, with no lamp height or
actual source visibility assigned. Compare each angle with its bearing's coarse
horizon, zeroing only the direct-component contribution below or equal to the
horizon. Preserve the original eligible-cell denominator and radiance units.
Unknown or masked inputs remain absent. Scattered light remains unknown in every
scenario, even where the direct contribution is zero.

At hypothetical 5° the St. John’s 2023 east/west means change from
1.763813/16.231698 to 0.216926/6.320422. For 2024 they change from
1.522777/16.367661 to 0.158403/6.429593. Whitbourne's 5° scenario retains
0.450441/0.013079 in 2023 and 0.462532/0.022174 in 2024. Directional ordering
persists at 5° for these windows. At 0° the St. John’s direct contribution is
zero in all four sectors, so a meaningful difference is absent under that
assumption. This sensitivity shows dependence on assumed ray angle. It is not
a ground-brightness estimate or measured shielding result.

The same calculation runs for all 24 crops, including January snow and missing
August coverage. Four focused checks now pass with NumPy available, including
continuity across 359.999999°/0° at both sites. This supersedes the earlier missing
terrain-sensitivity finding for the explicitly approximate scenario. Actual
lamp geometry, local obstructions and scattered brightness remain unknown by
design. The verified native-source and scenario evidence is ready for #471.

## Distance and area weighting

The rerun now emits `distance_direction` for 0–2, 2–5, 5–10 and ≥10 km
bands using great-circle distances to native cell centres. Areas use the
spherical latitude bounds of each 15 arc-second cell. `total` and total area
include missing pixels. Eligible count and area are separate. Every row retains
its bearing, band, date and asset identity, along with age range where applicable.
Age fill 255, fractional, masked and nonfinite ages remain unknown. No composite
age is inferred. Asset name, date and exact field key must agree.

The earlier unweighted arithmetic is retained as `sectors` for reproducibility.
`area_weighted_sectors`, `distance_direction` and direct-scenario means now use
cell area. Annual radiance units are nW/sr/cm². Daily values remain in the
retained Earth Engine representation without another scale conversion. Code 0
is the shared accepted daily class in the reviewed descriptions. Other classes
with conflicting interpretations remain excluded with their raw codes retained.

| Site and annual window | East 0–2 km | West 0–2 km | East 2–5 km | West 2–5 km |
|---|---|---|---|---|
| St. John’s 2023 | 18.823522 | 35.592746 | 2.119518 | 24.992724 |
| St. John’s 2024 | 16.496645 | 36.711015 | 1.940149 | 25.243093 |
| Whitbourne 2023 | 2.356413 | 0.034530 | 0.783545 | 0.000000 |
| Whitbourne 2024 | 2.421149 | 0.041099 | 0.797619 | 0.000000 |

All-crop weighted east/west means are 1.763782/16.233280 and
1.522751/16.369284 for St. John’s, then 0.450440/0.013074 and
0.462542/0.022166 for Whitbourne. Near-cell radiance dominates some directions,
so the full distance table accompanies every rerun. Sector bands at the crop
edge have partial spatial coverage. Zero with positive coverage is a native
composite value and does not establish the absence of lights.

Five focused checks pass, including a known equatorial distance, latitude-area
ratio and invalid retrieval ages. All 24 actual crops rerun successfully. No
provider calls, changes to the cache or new spending occurred.
