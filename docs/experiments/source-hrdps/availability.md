# HRDPS availability review

Keep HRDPS as a conditional regional forecast candidate. Prune WMS from numeric ingestion and defer WCS until field and timing contracts are demonstrated. Checked 2026-12-21 for #52 and #22. This is documentation research and synthetic evidence, with no dataset retrieval or measured skill.

## Forecast window and identity

The [official HRDPS guide](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-data/nwp_hrdps/readme_hrdps-datamart_en.md) documents 00, 06, 12 and 18 UTC runs, hourly leads through 48 hours and a rotated 2.5 km continental grid. Some WEonG diagnostics begin at lead 001. Raw HRDPS and postprocessed HRDPS-WEonG must remain distinct. Neither is an observation or a nowcast. Run time is initialization, not delivery. No guaranteed completion latency was established. Notifications and actual validated receipt must be recorded separately.

TCDC describes total cloud, not verified low cloud. VISIFG and VISLFG describe ice and liquid fog visibility, not general visibility. The level conflict and decoder limitations in [research](research.md) remain unresolved. Spatial resolution alone proves neither site coverage nor local forecast skill. Current model version and historical version transition dates remain unverified. Do not combine historical grids or model editions without preserving their identifiers.

## Routes and pruning

All six existing route keys appear once in [dispositions.csv](dispositions.csv). Recommendations concern the purposes shown, not every possible use of each service.

| Route | Recommendation and purpose | Availability and reconsideration |
|---|---|---|
| Catalogue | Keep for discovery | Metadata has no forecast horizon or receipt clock. Revisit if links cease identifying current products. |
| Datamart | Keep for conditional numeric forecasts | GRIB2 field, level, cycle and lead files. Verify required semantics and complete decoding before use. |
| HPFX | Fallback for equivalent numeric forecasts | Same distribution family, not independent evidence. Verify exact slot and content equivalence before replacing a missing primary. |
| GeoMet WMS | Rejected for numeric low-cloud ingestion | Rendered pixels cannot preserve raw values and masks. Retain its documented display role outside this purpose. Revisit only with a numeric contract. |
| GeoMet WCS | Deferred for numeric coverage | Field identifiers, run metadata, archive duration and complete responses remain unverified. Revisit after a documented coverage contract. |
| Local retained | Keep for receipt-backed replay | Only immutable complete versions with recorded receipts qualify. Seven-day payload retention limits later replay. |

## Rolling files versus historical requests

The [Datamart documentation](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/msc-datamart/readme_en.md) specifies date-root directories and currently 30 days of retention, dependent on disk space. HPFX also retains 30 days with best-effort connectivity. This is rolling forecast storage, not a long-term archive or guarantee of every field. Actual earliest and latest populated timestamps and gaps were not inspected. HPFX has existed since spring 2019, which does not establish available forecast history from 2019.

For a retained date use the documented date-root `YYYYMMDD/WXO-DD/` and product hierarchy `model_hrdps/continental/2.5km/HH/hhh/`. Preserve the exact notification path and filename. The product guide also uses a `today` alias. These are access patterns, not evidence that any requested file exists. Use Sarracenia for ongoing retrieval and a validated local GRIB2 reader such as ecCodes through cfgrib. The [client matrix and examples](research.md) distinguish retrieval from decoding. OWSLib support alone cannot establish GeoMet product coverage.

For older forecasts the [official FAQ](https://eccc-msc.github.io/open-data/faq/readme_en/) documents a separate cost-recovery request service, with five-year forecast retention and no online archive retrieval service. It quotes $118/hour with a $118 minimum to retrieve or recreate data. Currency and the final estimate should be confirmed before any order. Send the FAQ form to its listed ECCC client address only under separate authorization, specifying HRDPS, forecast rather than analysis, variables, dates, runs, leads, domain, resolution, levels and delivery. The form lists FTP delivery. Exact format, earliest surviving date, missing cycles and original versus recreated version must be confirmed in the quote. No request was sent. This option is deferred procurement research, not an invented seventh supported route in the existing inventory.

A five-year policy does not certify that every HRDPS field exists back to 2021-12-21. A recreated or later backfilled forecast supports retrospective study only unless independent evidence establishes the original version and timely receipt. The [climate archive](https://climate.weather.gc.ca/FAQ_e.html) contains past station observations, which can label outcomes but cannot replace forecast vintages. GeoMet historical coverage is unknown here. Catalogue metadata supplies no archive guarantee.

Public documentation was checked on 2026-12-21. The cited Markdown and FAQ do not state publication dates in the retrieved text. The rendered product pages failed to open, so the official documentation repository supplied the product and distribution evidence. Search-visible FAQ text supplied the historical service evidence. Dates in example filenames are not archive endpoints. Public access does not eliminate local storage and compute costs. Apply the dated licence and usage-policy evidence in [research](research.md), including attribution, third-party exclusions and systematic-acquisition rules, before authorized collection. No entitlement to paid recovery is implied.

## Synthetic decision and handoff

At 2027-01-10 00:00 UTC, or January 9 at 20:30 in America/St_Johns, compare illustrative St. John's and Whitbourne cells for 02:00 UTC. The new offline case uses a fictional January 9 18 UTC run at lead 8 with complete receipt at 23:50 UTC. Both site records qualify. A correction first received at 00:10 cannot change that decision. Missing receipt, a wrong site, a different valid hour, a map, fill data or partial content yields no paired comparison. A 48-hour-old run cannot supply a lead beyond the documented horizon. These are synthetic eligibility checks, not actual delivery measurements. The older fixture's fictional 23 UTC issue remains a generic conversion test, not an HRDPS initialization claim.

[proof.py](proof.py) runs the new [availability checks](availability_check.py) alongside the original conversion and native framing checks. Record run initialization, actual issue and publication when known, first complete validated receipt, valid time and interval, revision order evidence, checksum, product/model version, parameter and decoder tables, grid/level, both site identities, deterministic identity and provenance going forward. Missing publication remains unknown. Preserve decision manifests and original versions rather than overwriting corrections.

Handoff to #22 is conditional GRIB use for validated fields and abstention for unverified low cloud/general visibility. #50 receives route priorities. Historical retrieval requires separate cost authorization and original-version evidence. Confirmed field semantics, measured arrival coverage, decoder validation and archive quotations could change these recommendations. No operational adapter or collection is authorized by this review.
