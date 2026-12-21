# SRS availability review

Checked 2026-12-21 for #82. **Keep SRS for historical optical research and matching calibration. Defer local live decision use until camera coverage and latency are established.** Prune preview imagery from quantitative replay. The [recommendations](dispositions.csv) cover all four unchanged [routes](routes.csv). These are priorities for specified uses, not proof of operational access.

## Forward coverage and route choice

| Route | Recommendation and purpose | Future coverage and cadence | Historical availability and reconsideration |
|---|---|---|---|
| archive | Historical only for optical observations | No forecast or event prediction. Exposure intervals describe past measurements. Native cadence varies by instrument and channel and is unverified here. No model initialization or forecast valid step applies. | Backfill through Core file URL listings by dataset, station and UTC interval, then retrieve the listed original files. Keep for regional research. Reconsider live use after a relevant footprint and measured receipt lag are established. |
| calibration | Keep for camera georeferencing | Static context valid for a camera and interval, not future aurora. No scheduled model cycle. Publication and replacement cadence remain unknown. | Select the camera's skymap dataset and exposure interval. Keep original calibration and identity. Reconsider selection if camera, lens, channel or validity changes. |
| preview | Rejected for quantitative historical replay | Latest observed display, not a forecast. Stream update frequency and delivery lag are not guaranteed in the reviewed documentation. | Mutable latest endpoint does not recover an as-received historical frame. Reconsider only a separately scoped display use with verified timestamp, footprint and permission. |
| cache | Fallback for previously received evidence | No new information or forecast horizon. Refresh follows authorized capture, not a provider run schedule. | Eligible originals and calibration can survive an outage. Reconsider if provenance, rights or completeness cannot be established. Never use later backfill to manufacture earlier receipt. |

[Real-time documentation](https://data.phys.ucalgary.ca/data/realtime.html) specifies anonymous HTTP GET `/api/v1/rt/{id}/latest` and a WebSocket option. The stream ID and update header do not establish exposure or first complete receipt. Actual delivery and expected lag must be measured separately. No receipt measurement was made here.

[THEMIS documentation](https://data.phys.ucalgary.ca/data/datasets/themis_asi.html) identifies white-light `THEMIS_ASI_RAW` and `THEMIS_ASI_SKYMAP_IDLSAV`. Its verified and unverified version-001 grid products are distinct processed datasets and cannot silently replace raw frames. Calibration is an IDL save product. Exact binary image format, exposure metadata and reader fidelity still need instrument-specific verification. Other arrays and channels must be discovered separately. The selected API 1.91.1 contract is an interface version, not a camera or scientific processing version.

The [availability guide](https://data.phys.ucalgary.ca/data/availability.html) describes day-level coverage by instrument and product. It does not certify complete exposures or historical publication. Earliest and latest populated dates, station gaps, native cadence, calibration edition history and retention duration are unknown for the selected routes. No archive query was performed. Past observations and revised calibrations are not historical forecast vintages. A reconstructed calibration may support retrospective analysis while remaining ineligible for exact decision replay.

## Backfill and capture

Use [Core's existing request plan](core/README.md) with dataset name, `site_uid`, start and end. The sample `gill` is an illustrative station identifier, not either Newfoundland site. The listing returns URLs and dataset metadata. Preserve count and nullable byte totals and stop on incomplete listings. Use the provider-recommended [PyAuroraX workflow](https://data.phys.ucalgary.ca/tools/software/) for optical download and decoding, including calibration selection. The [SDK reference](https://aurorax.space/docs/developer/pyaurorax/) rendered only a JavaScript shell during this check, so no new method signature is asserted. The existing offline recipe supplies request arguments without executing an SDK. Local cache reads have no provider endpoint. Mirrors are not independent observations.

Record dataset and processing version, station, camera, channel, exposure interval, calibration identifier and validity, native units, source URL, content identity, publication when known, actual first complete receipt for both frame and calibration, and every later revision separately. Preserve missing publication as unknown. Ensemble member and forecast initialization are inapplicable. Record target site and footprint association explicitly rather than assuming a national network covers St. John's or Whitbourne.

## Access and dated evidence

All linked public pages were checked 2026-12-21. They show no page publication date, so this is an audit date, not a release date. The [provider announcement dated 2024-06-21](https://data.phys.ucalgary.ca/news/posts/2024-06-21-pyaurorax-idlaurorax-v1.html) remains the earlier report's software release reference, not an archive start date.

The [archive overview](https://data.phys.ucalgary.ca/data/) explicitly documents free access without authentication. This resolves the earlier report's uncertainty about basic download entitlement. Local compute, transfer and storage estimates in [README](README.md) still apply. Numeric rate limits, paid terms and latency guarantees remain unknown. The [data policy](https://data.phys.ucalgary.ca/data/data_policy.html) requires dataset attribution, written consent for redistribution and a signed agreement for commercial use. Its long-term preservation and timely delivery commitments are best effort. They establish neither a retention deadline nor a delivery SLA. Rehosting previews or cached originals is not authorized by public download access.

## Synthetic departure example

For St. John's and Whitbourne, the decision is 2027-01-10 00:00 UTC, or January 9 at 20:30 in America/St_Johns, and target is 02:00 UTC. The [fixture](fixture.json) invents a 23:50 exposure received at 23:51. The extended [proof](proof.py) assigns an explicitly synthetic camera to each site and separately records calibration receipt at 23:40. Both can be eligible recent context under an illustrative 15-minute freshness rule. This rule is a test choice, not demonstrated scientific usefulness. Neither frame predicts 02:00 conditions.

Missing calibration or frame receipt, receipt at 00:10, wrong camera, wrong channel, wrong site and stale exposure each fail. A revision first received at 00:10 does not change the midnight selection but can replace it at a later cutoff. An unavailable primary can use an eligible retained original or abstain. Missing frames remain unknown outcomes. The tests prove filtering semantics only, not Newfoundland coverage or native file correctness.

Handoff to #29, #39 and #50 should retain historical research and calibration candidates, remove quantitative dependence on previews and hold operational local use. A verified relevant footprint, permissible capture, native decoding and measured complete-receipt delays could change that recommendation. There is no documented future forecast coverage in these optical routes.
