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
