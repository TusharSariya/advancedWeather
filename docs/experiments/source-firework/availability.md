# FireWork availability review

**Prune standalone FireWork from new live acquisition.** Checked 2026-12-21 for #65. The [official changelog](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_raqdps-fw/changelog_raqdps-fw_en.md) dates its merger into RAQDPS version 25 to 2024-06-11 at 12 UTC. Keep historical forecast research conditional on obtaining actual vintages. Assess the successor separately before adopting it. This supersedes the earlier live-delivery recommendation in [README](README.md), while preserving its historical audit and contracts.

The [successor changelog](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_raqdps/changelog_raqdps_en.md) confirms wildfire integration in June 2024 and lists v25.1.0 on 2026-04-14. Neither changelog establishes continued FireWork filename or layer aliases. Existing legacy pages alone do not establish compatibility. Successor implementation remains outside this review.

## Route decisions

[dispositions.csv](dispositions.csv) matches all four original route identities. Recommendations concern this observing comparison, not every possible use.

| Route | Disposition and purpose | Limits and reconsideration |
|---|---|---|
| HTTPS GRIB2 | Historical only for old numerical forecasts | Legacy documented rolling retention is not a present archive. Require provider confirmation of specific dates and original versions. |
| AMQP | Deferred for new FireWork delivery | Notifications do not create a forecast or an independent source. Reconsider only with evidence of a current supported product identity. |
| Display | Rejected as a numerical concentration substitute | Colour is not a measurement or optical extinction. A separately validated WCS coverage would be a different numerical use, requiring field/time metadata. |
| Local synthetic | Fallback for offline replay exercises | No real forecast entitlement or live coverage. Reconsider real use only after compatible native fields and receipt manifests exist. |

## Forecast fields and clocks

The [legacy file specification](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_raqdps-fw/readme_raqdps-fw-datamart_en.md) documents deterministic 00/12 UTC initializations, hourly leads 000–072 and 24 days of rolling forecasts. The documented path is `model_raqdps-fw/10km/grib2/{HH}/{hhh}/` with date, run, variable, level, rotated grid and lead in each GRIB2 filename. The 2020-05-21 example is an identifier example, not an archive guarantee. Neither scheduled release hour nor actual delivery latency is established. AMQP reports file availability, but complete receipt and decoding must precede eligibility. These are forecasts, not observations, static editions or an event alert service.

The [variable list](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/assets/csv/RAQDPS-FW_Variables-List_en.csv) distinguishes PM2.5 and PM10 totals from their differences against RAQDPS, each at surface and column. A difference cannot replace total concentration. The table prints kg/m³ for column too, whereas the [GeoMet documentation](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_raqdps-fw/readme_raqdps-fw-geomet_en.md) shows a column legend in µg/m². Preserve this inconsistency pending native metadata verification. Neither field is optical depth. Native temporal statistics remain unverified. The synthetic one-hour mean is not a provider claim.

GeoMet documents WMS and WCS plus layer `RAQDPS-FW.EATM_PM2.5-DIFF`. WMS capability dimensions describe served run and valid times, not first receipt. Current layer coverage, forecast retention, WCS metadata and latency were not tested. Do not apply Datamart retention to GeoMet. Generic GIS clients can display WMS, but image colours cannot recover native quantitative precision. The existing [SDK and file contract](datamart/README.md) retains Sarracenia retrieval and cfgrib/ecCodes decoding candidates, neither verified end to end here.

## Historical bounds and backfill

The changelog's earliest entry is 2016-04-14, a seasonal activation, not the first available vintage. It records later seasonal activations and version changes including v23 in 2021 and v24 in 2022 before the 2024 merger. Winter continuity must not be assumed. Actual first and last retained files, outages and revision histories remain unknown. Canada/US coverage at approximately 10 km does not verify a usable cell at either example site.

For older vintages, the [ECCC FAQ](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/faq/readme_en.md) directs requests to the cost-recovery archive service, with model, fields, dates, run hours, leads, domain, resolution and levels specified. It states five-year forecast retention and $118/hour with $118 minimum, without establishing FireWork-specific coverage or currency in that paragraph. Seek a quote and explicit spending authorization before requesting service. It can retrieve or recreate data, so require original-versus-reconstructed provenance. A reconstruction or today's backfill does not establish past availability. No historical observations are supplied by these routes.

The overview links the ECCC end-user licence and usage policy. Applicable retention, redistribution, quotas and successor entitlements still require validation. Public file access does not eliminate local compute, transfer or storage costs. Existing dry estimates remain estimates, and no payloads, accounts or paid requests were used. Publication dates are absent on the file, variable, GeoMet and FAQ pages reviewed. The dated changelog entries supply event dates only. Rendered pages failed on this check, so official repository sources above were used.

## Synthetic cutoff and handoff

For 2027-01-10 00:00 UTC, target 02:00 UTC, no standalone 2027 FireWork run is justified. The two-site exercise uses invented St. John's and Whitbourne rows from a hypothetical 12 UTC run on January 9 at lead 14. This is a counterfactual clock test of the legacy field contract, not a hypothetical successor forecast. A complete compatible version received at 23:50 is eligible only inside the synthetic exercise. Real standalone FireWork must abstain for this date regardless of receipt. Missing receipt, wrong site or target, a stale run beyond 72 hours, column/difference substitution and a revision first received at 00:10 must not change the midnight result. The later cutoff may select the revision. This does not assert winter operations or future coverage.

[proof.py](proof.py) runs the original surface and SDK checks plus [availability_check.py](availability_check.py), including table integrity and these cutoff cases. For a later authorized capture, record model/version, run and issue, provider publication if known, first complete receipt, validity and statistical interval, native units/level/parameter, grid and site selection, deterministic identity, bytes/checksum, revision provenance and missingness. Never invent ensemble members. Keep originals when revisions arrive.

Consumers #23 and #27 should review RAQDPS successor semantics and actual column units before using smoke as an observing predictor. #16 needs receipt evidence for exact replay. New documentation of an equivalent current product, dated archive inventory or measured incremental value could change these recommendations. No observed forecast skill, live SDK operation or archive completeness was measured.
