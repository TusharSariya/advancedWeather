# CAMS availability review

Keep CAMS as a candidate for column aerosol context through cdsapi. Prune charts from numerical comparisons and defer advanced job control until needed. This is a recommendation for #27 and #50, checked 2026-12-21 with public documentation and synthetic evidence only. It grants no collection or spending authority.

## Coverage and timing

The [ADS catalogue](https://ads.atmosphere.copernicus.eu/datasets/cams-global-atmospheric-composition-forecasts?tab=overview), with no publication date displayed, describes global 0.4° forecasts from 2015 to present. The horizon is five days, with hourly single-level and three-hourly multilevel output. Forecasts initialize at 00 and 12 UTC. GRIB is available with optional NetCDF conversion. Total aerosol optical depth at 550 nm is dimensionless. Surface particulate mass concentration cannot replace it. These are forecasts, not direct observations or observing-success probabilities. Regional forecasts and reanalysis are distinct products.

The [ECMWF knowledge base](https://confluence.ecmwf.int/spaces/CKB/pages/212454117/CAMS+Global+atmospheric+composition+forecast+data+documentation), updated 2026-10-26, gives availability deadlines of 10 UTC for the 00 UTC run and 22 UTC for the 12 UTC run, while warning of ADS delays. A deadline does not prove receipt. Before 2016-06-21 only the 00 UTC run existed. Cycle 50r1 began 2026-05-12. Analysis is an assimilated estimate, available through API with analysis type and zero lead, not through the web form. It supplies no future forecast lead. The separate time-critical portal holds a subset for three days. Paid dissemination and entitlement-dependent MARS are not adopted by this review. The old public Web API ended 2021-06-30.

Earliest coverage is documented only to year precision here. Latest populated run, missing intervals, exact version retention and guaranteed archive lifetime remain unverified. A catalogue end of “present” is not evidence for the illustrative 2027 night. Historical retrieval can reconstruct model inputs, but cannot establish when our system possessed them. Reanalysis, revised files and retrospective backfills cannot silently become original forecast vintages.

## Route decisions

The [dispositions](dispositions.csv) join exactly to the five existing [routes](routes.csv). These are priorities for numerical 550 nm column context, not access claims.

| Route | Recommendation and backfill path | Limitation and reconsideration |
|---|---|---|
| ADS web | Fallback for manual selection of the same dataset, date, initialization, lead and variable | Same archive as API, not independent evidence. Reconsider as baseline if automated jobs are impractical |
| cdsapi | Keep for current and historical forecast jobs using `Client.retrieve` | Queue and complete download determine receipt. Reconsider if rights, complete fields or useful delivery cannot be established |
| Advanced client | Deferred for the same ADS archive with asynchronous job control | Adds no coverage. Revisit only when measured job management needs justify it |
| Charts | Rejected for numerical optical-depth replay | Rendered displays lack the retained numeric field contract. Visual context remains possible. Reconsider only with a documented numerical export preserving identity |
| Retained file | Fallback for outage and exact replay with receipt manifest | Only previously captured complete versions survive. Reconsider if retention rights or completeness fail |

For backfill select `cams-global-atmospheric-composition-forecasts`, the historical date and 00/12 initialization, `total_aerosol_optical_depth_550nm`, explicit forecast leads and GRIB in the ADS form. Use its generated request through cdsapi. The [existing recipe](ads/recipes.py) is an offline example, not a verified live request. Preserve run, model cycle, field, wavelength, grid and encoding across decoding. A current re-download is a reconstruction unless original availability evidence survives. Local files have only their manifest's coverage, with no additional provider horizon. Chart archive dates and numerical export are unverified.

The [ADS client guide](https://ads.atmosphere.copernicus.eu/how-to-api), checked 2026-12-21 with no publication date displayed, requires account/token setup and manual dataset terms acceptance. It documents cdsapi and the incubating advanced client. GRIB decoding is separate from retrieval. Registered ADS remains the candidate no-charge baseline, with effective rights, quotas and retention still requiring confirmation. The [cost formulas and SDK comparison](README.md) remain applicable. No trial, fee waiver, measured latency or byte estimate has been newly verified.

## Synthetic decision and handoff

At 2027-01-10 00:00 UTC, or January 9 at 20:30 in America/St_Johns, compare St. John's and Whitbourne for 02:00 UTC. The [proof](proof.py) extends the existing [fixture](fixture.json) to both public site aliases. A January 9 12 UTC forecast with lead 14 hours and complete receipt at 23:50 has eligible optical depth 0.12 at 550 nm. A correction received at 00:10 is excluded at midnight and eligible at the later cutoff. Removing receipt or either site prevents comparison. A wrong product, cycle, site, wavelength or target is excluded. A stale run outside the five-day horizon cannot qualify just because its arithmetic valid time matches.

Record source issue and initialization, known publication separately from scheduled delivery, first complete receipt, job status, expected and actual bytes, valid time and lead, content identity, revisions, request, model cycle, grid, site mapping and original units. Deterministic CAMS has no ensemble member to invent. Preserve unknown publication as unknown. Record conversion and licence provenance. A later revision never overwrites the earlier decision's selected version.

Handoff to #27 is the route choice and semantic gate, with #16 receipt evidence required for replay. Revisit after authorized samples verify conversion, terms, archive gaps and useful arrival times. Independent observed outcomes are needed before any skill claim. The offline proof checks route coverage and negative tables alongside cutoff, identity, missing-site and stale-input cases. No live request, actual 2027 coverage or field calibration was tested.
