# Seeing benchmark recommendation (#30)

Reviewed 2026-12-22 UTC. No current numerical seeing benchmark for eastern Newfoundland was verified. Keep Canadian graphics as manual context and defer numerical ingestion. These are policy tests and documentation findings, not measured forecast skill. Current payload verification remains **pending**.

## Evidence and comparison

The [existing audit](../../research/atmosphere.md#endpoint-checks) recorded `20251104T00Z` alpha directory filenames and December 2026 image links on 2026-12-21. Those are historical observations, not today's listing or decoded payload times. The [source review](../source-rdps-astro/availability.md) already separates archive and numeric access gaps.

| Reference | Geography, fields and form | Cycle, lead and validity | Latency, rights and history |
|---|---|---|---|
| [RDPS specification](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_rdps/readme_astro-rdps-datamart-alpha_en.md) | North American 35 km grid; SEEI atmospheric blur category and TRSP transparency category; GRIB2. Existing source contract records 0–5 categories, not arcseconds | 00/06/12/18 UTC; hourly 0–84 h; reference plus lead defines valid time | No measured delivery latency; guide says 24 h retention. Current files, category legend and payload decode unverified. Reuse/retention rights unresolved in inherited audit |
| [Seeing display](https://weather.gc.ca/astro/seeing_e.html) | North American zenith forecast graphics; Newfoundland grid coverage is not site accuracy | Four UTC cycle columns verified today; T+hh described relative to run; prior source review describes 3 h graphics | Page modified 2026-12-02 is not issuance. Current image payload not fetched; latency and image archive unknown; no image copied |
| [Transparency display](https://weather.gc.ca/astro/transparence_e.html) | North American sky clarity graphics; extinction-related, not blur | Four UTC cycle columns and T+hh verified today; prior review describes hourly graphics | Same metadata limits; no current image validity or reusable numeric service verified |
| [ESO DIMM](https://www.eso.org/sci/facilities/paranal/astroclimate/asm-instruments.html) | Paranal, Chile; measured integrated atmospheric seeing in arcseconds, normalized to zenith at 500 nm | Observation time, no issue cycle or forecast lead | Instrument reference only, geographically unsuitable as a Newfoundland label. [Archive documentation](https://archive.eso.org/wdb/help/eso/ambient_paranal.html) describes historical instrument generations; current delivery latency and redistribution rights not checked; no data retrieved |
| Proposed local DIMM and calibrated stellar photometry | Eastern Newfoundland at observing sites; DIMM for blur, photometric extinction for transparency | Timestamp each measurement; proposed minute summaries during paired observing windows, no forecast horizon | No installed instrument or collection verified. Owner-controlled retention/consent and instrument costs require a later plan |

Documentation retrieval today: seven explicit web opens (four first batch, three second batch), then one search for official DIMM documentation. Three opens succeeded: seeing, corrected `transparence_e.html`, and the raw official product specification. Four returned tool accessibility errors (rendered product guide, incorrect transparency spelling, two ESO paths). Search returned official instrument and archive documentation. These were documentation requests; tool-managed transferred bytes and precise receipt seconds are unavailable. No raw listing, GRIB or image payload request was made. Optional manual data session: **0 requests, 0 bytes, not started** because reusable payload rights remained unresolved. No cloud spend, credentials, data redistribution or unattended scraping. This record cannot establish current stale/recovered feed status.

## Freshness policy proposal

Apply this policy to decoded payload metadata, never HTTP Date, Last-Modified or page modification time. Preserve source issuance/reference, valid time, first completed receipt, revision identity, field, grid, legend and deterministic-member identity separately. Directory names are discovery hints; disagreeing or absent payload metadata causes exclusion. Unknown times remain unknown, never zero age.

For each decision enumerate candidate cycles newest first. Require all requested sites, SEEI/TRSP fields and hourly valid times covering the same session (including setup/access/return where relevant), with no missing grid cells, decoder errors or mismatched cycles. A run is complete **for that request**, not necessarily for all 85 leads. Compare decoded reference and lead against filename and reject disagreement. Do not splice partial cycles. Select the newest complete, timely received eligible cycle; an older complete cycle is allowed only within the same age bound. If none qualify, abstain.

Proposed provider delay allowance: three hours beyond the six-hour cycle interval, so oldest acceptable issuance is decision minus nine hours (inclusive). This is a conservative experiment setting permitting one normal cycle plus delivery margin, not a provider SLA or measured latency. Measure receipt delays before adoption, review thresholds with #31, and report sensitivity at six/nine/twelve hours. A recent issuance that misses any session time fails separately. Receipt after decision cannot support replay, even if payload issue is old. Historical files without contemporary receipt evidence support retrospective forecast comparison only, not strict decision replay. Release and receipt must not be conflated.

The [offline proof](proof.py) exercises normalized metadata; it does not parse GRIB, prove completeness of real files or enforce geographic/legend matching. Its `complete` flag stands for those adapter checks. All values are synthetic, including the copied old run date. UTC joins are required; display local dates with `America/St_Johns` downstream.

Run from repository root:

```sh
python3 -B docs/experiments/30-seeing-benchmark/proof.py
python3 -B docs/experiments/source-rdps-astro/proof.py
```

Expected and observed: nine cases PASS, plus inherited source proof PASS. At simulated decision 2026-12-22 20:00 UTC, the November 2025 run fails `stale_issue` at 9932 hours despite HTTP 200. Wrong session fails `session_not_covered` at two hours; missing issuance fails `missing_issue` with unknown age; incomplete run fails `incomplete_run` at two hours; fresh reference passes at two hours. Additional cases cover missing/late receipt and the inclusive nine-hour limit. The first run caught an incorrect hand-calculated old-run age; expected age was corrected to match elapsed UTC time.

## Selection and handoff

| Use | Recommendation | Unsupported state |
|---|---|---|
| Live numerical guidance | Abstain until current complete decoded fields, rights and receipt latency are verified | A fresh chart or HTTP success cannot admit numeric data |
| Retrospective benchmark | Retained original forecasts with provenance; archive availability inquiry remains pending | No verified SEEI/TRSP backfill or issue-time availability history; cost-recovery archive is not authorized |
| Visual inspection | Manually inspect official charts with visible run, valid time and legend | Missing timestamp, stale cycle, session mismatch, unknown legend |
| Validation for #31 | Propose local DIMM paired with quality-controlled telescope FWHM; separate stellar photometry | ESO measurements are not Newfoundland observations; soundings are context, not direct seeing truth |

DIMM can validate atmospheric blur. Telescope FWHM also contains focus, tracking, optics, exposure and local dome/ground effects, so retain those quality flags rather than calling every blurred frame atmospheric failure. Photometry corrected for airmass and instrument response can validate extinction; TRSP is a forecast proxy, not observed extinction. Neither transparency nor sky brightness alone validates turbulence. Never assign arcseconds to undocumented image colours. Keep missing observations distinct from failures and camera, visual and telescope outcomes distinct.

Handoff to #9/#31: the stale-feed and session coverage acceptance cases are reproducible; current numeric coverage, live payload times, local instrument availability, rights, archive coverage and measured skill remain unresolved. No provider or shared inventory changed; historical audit dates are preserved. No acquisition or implementation is authorized by this proposal.
