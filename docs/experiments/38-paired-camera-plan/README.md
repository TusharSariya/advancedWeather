# Two-site camera pilot proposal

Planning only, 2026-12-22; Refs #38, parent #13. No hosts, locations or field measurements exist in this artifact. All records are synthetic. The supplied November 2026 station sample (2/13 with horizontal visibility) is input context, not revalidated here and not directional optical truth. See [experiment protocol](../README.md), [atmosphere](../../research/atmosphere.md) and [landscape](../../research/landscape.md).

## Decision and coverage

Propose a later, separately authorized 42-night pilot at fictional COAST-A and INLAND-B, preceded by seven commissioning nights. Capture every scheduled night regardless of forecast or travel. Freeze a common target sector, UTC window and exposure configuration before outcomes; compare a 30-minute uninterrupted camera-visible interval within 00:00–04:00 UTC. Camera proxies cannot establish the value of a drive without access, setup, return deadlines and separate observer outcomes.

| Question | Existing-equipment/no-new-hardware baseline | Two matched cameras | Remaining measurement |
|---|---|---|---|
| Target-sector cloud and star detectability | Existing camera/manual diary where available; unvisited site unknown | Simultaneous sector labels, including no-travel nights | Validate labels against blinded human inspection |
| Horizon obstruction | Daylight host-approved sketch; coarse terrain context | Calibrated sky mask and fixed pointing | On-site obstruction check, seasonal change |
| Fog/transparency | Station context only, sparse visibility | Relative star loss/background, confounded by dew and exposure | Calibrated photometry and independent lens-health check |
| Seeing/planet detail | No reliable counterfactual | Wide-angle frames insufficient | Telescope FWHM with focus/tracking controls or seeing instrument |
| Visual success/comfort/access | Voluntary observer diary only | Not identified by camera success | Human observer, legal access and actual trip record |

Baseline costs less and can test diary logistics but cannot resolve avoided-site selection bias. Two cameras improve paired sky coverage, not randomized travel effects or calibrated forecast percentages. Keep clear/cloudy/unknown distinct; unknown sensor status never means cloudy.

## Practical design and schedule

Use matched visible-band cameras with fixed wide-angle lenses, stable mounts and local controllers. Raspberry Pi's [primary hardware documentation](https://www.raspberrypi.com/documentation/accessories/camera.html), inspected 2026-12-22, lists the HQ camera with interchangeable CS/M12 lenses; lens choice determines field of view. This is a candidate architecture, not a procurement recommendation or weather rating. Manufacturer product-page access failed; no vendor prices were verified.

Survey horizon and mask neighbouring buildings, roads, windows and all non-sky pixels before saving any frame. Choose a common synthetic sector (azimuth 120–180°, altitude 25–65°); actual target tracking may require a different sector and a new frozen protocol. Record plate-solution version and residual; reject a solution exceeding proposed 0.5° residual or a sector outside the calibrated mask. Calibrate distortion, dark frames, flat field, focus and gain in commissioning, then weekly and after any intervention. Cross-check cameras side by side before separating them.

Provide protected power, secured cables, weatherproof enclosure, sealed optical window, controlled lens heater, temperature/humidity sensing and approved installation. Weatherproofing and electrical suitability require installer review; no unattended installation until verified. Log heater duty, sensor temperature, saturation, dew evidence, rain/snow and maintenance. Stop locally on water ingress, overheating or unsafe mounting; never request a risky maintenance visit. Inspect weekly and after storms when safe; retain spare storage, heater and optical window.

Schedule 12 hours/night at 60-second cadence for capacity planning, with the four-hour comparison window inside it. Fixed 10-second exposure and gain 1 are initial assumptions, subject to commissioning. Exposure/gain/white-balance changes create a new configuration stratum: do not compare brightness or star counts across it without calibration. Saturated moonlit frames and short exposures can change apparent detectability without changing cloud. Retain exposure start/end, not merely filename time.

Synchronize clocks before and after each night and record a conservative error bound, last synchronization and monotonic elapsed time. Pair only if midpoint difference plus both clock-error bounds is at most two seconds. Unknown error rejects pairing. A network outage permits local capture if clock bounds remain valid; queue locally, record actual later availability and never backdate it. A camera outage leaves the other site's marginal outcome identifiable, paired outcome unknown. Resume only after health and calibration checks.

## Duration and continuation

Commissioning labels do not count toward study evidence. After 42 study nights require at least 24 usable paired nights, at least eight independent weather events, and at least six clear and six cloudy paired nights. A usable night has at least 90% valid paired slots in the common window; report gap distribution separately, because 90% alone cannot prove a continuous 30-minute interval. Group consecutive nights from the same weather system as one event, documented without examining success contrasts; unresolved grouping is one event. These are feasibility thresholds, not power or calibration claims. Hold out the final two events from threshold tuning. Report counts, exclusions and away-only/home-only contrasts by event, with no probability claim.

If thresholds fail, stop and review missingness by site/weather/travel; extension to 84 nights requires new authorization and refreshed costs/consent. Stop early for consent withdrawal, unsafe equipment, masking failure, more than three consecutive paired outages, or storage/traffic caps below. Go means permission to propose a subsequent study, not permission to deploy. No-go if privacy cannot be protected or repeated dew/clock failure makes weather-dependent missingness unresolvable.

## Consent and lifecycle

Use the [blank checklist](consent.md) before any capture. Keep signatures, host contact details, coordinates and private masks outside Git. Local processing applies masks in memory before persistent storage; no audio or people detection. Keep masked images in an encrypted local seven-day rolling buffer, with no cloud image uploads or image backups. Keep minimal manifests and derived labels for 90 days; delete at expiry, including exported copies. Public output is aggregate/redacted only after review; avoid precise date/location combinations that identify hosts.

Only the named operator and named analyst have individual authenticated access; host can inspect their own retained records. Maintain access/deletion audit events without identifiers in public output. Withdrawal stops capture immediately, removes linked local and analyst copies within seven days and produces a private deletion confirmation. Explain that already published irreversible aggregates cannot necessarily be withdrawn; publish none until the withdrawal window and review are agreed. If deletion or masking cannot be confirmed, suspend the pilot.

## Cost and capacity assumptions

All values are CAD planning allowances as of 2026-12-22, not quotes, excluding tax/shipping. Zero spend for this study. No cloud service assumed. Obtain dated quotes and owner approval before purchase; ceiling is not spending authority.

| Item | Two-site allowance | Assumption |
|---|---:|---|
| Cameras/lenses/controllers/storage | 800–1,600 | Two matched units |
| Enclosures/heaters/power/mounts | 600–1,400 | Both sites, existing mains/network |
| Spares | 200–500 | Storage, window, heater |
| Installation/commissioning labour | 600–2,000 | 20–40 hours × 30–50/hour |
| Six-week maintenance/analysis | 720–2,400 | 24–48 hours × 30–50/hour |
| Power | 24.19–80.64 | 40–80 W combined × 24 h × 42 days × 0.60–1.00/kWh |
| Manifest traffic | 0–21 | Existing connection or allowance up to 0.50/day |
| Total | 2,944.19–8,001.64 | Tax/shipping and travel extra; quote before decision |

Baseline assumes existing devices, no procurement, 12–24 hours at 30–50/hour (360–1,200), existing power/network and no new image storage. Travel is excluded from both and must be explicitly budgeted if required. Existing connectivity is a prerequisite; cellular installation is outside this proposal.

Run `python3 -B docs/experiments/38-paired-camera-plan/check.py` from repository root. Decimal MB/GB: two cameras × 720 images/day × 2 MB = 2.88 GB/day; seven-day ring = 20.16 GB; all 42 nights would produce 120.96 GB but are not retained together. At 0.5–8 MB and 30–120 seconds cadence the bounds are 0.36–23.04 GB/day and 2.52–161.28 GB retained. Reserve 25% headroom: baseline 25.2 GB combined; maximum 201.6 GB. Provision at least 128 GB usable per site for the high bound, separately from OS space. Manifest allowance 2 kB/frame gives 2.88 MB/day, 259.2 MB/90 days, and 1,440 local records/day. One daily batch per camera means two outbound requests/day; no image upload. Maximum cadence doubles metadata figures. Stop capture before combined image bytes exceed 24 GB/day or either local ring exceeds 100 GB; stop transmission above 10 MB/day. Retention deletion continues during a capture stop.

## Acceptance evidence and handoff

[manifest.json](manifest.json) is a synthetic redacted record shape for #39, not a settled shared schema. Its expected outcomes are checked independently against the pairing/health rule in [check.py](check.py). Scheduled session: both clear, paired identifiable. Excess clock drift: marginal labels remain but paired timing unknown. Dew: affected site's atmosphere unknown. Single outage: surviving site only. No travel: both camera labels identifiable, visual/telescope outcomes unknown. Every case uses synthetic timestamps and aliases; no pixels or private coordinates are provided.

The executable also checks byte arithmetic and the uncertainty boundary, including unknown clock quality. Real timing precision, dew discrimination, image sizes, power, labels, consent practicality and event independence remain unverified. Handoff to #13 is a bounded feasibility proposal; #39 can consume redacted examples while preserving unknowns and actual availability. No field or forecast skill has been measured.
