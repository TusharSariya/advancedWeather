# GEPS availability review

Checked 2026-12-21 UTC for #61. Keep GEPS as a candidate Canadian member forecast comparison through AMQP and GRIB2. Prune probability images from member trajectories. This recommendation authorizes no collection and establishes no measured skill. [Route decisions](dispositions.csv) preserve every existing route and access key.

## Forecast and delivery coverage

| Route | Useful future information | Recommendation and limit |
|---|---|---|
| Datamart GRIB2 | Raw member forecasts, distinct from derived product files | Fallback for member delivery after verified discovery and decoding |
| AMQP via Sarracenia | Notifications and retrieval of the same files | Keep for prospective member capture. Notification is not complete receipt |
| GeoMet WMS | Derived probability forecast display | Rejected for member trajectories. Keep outside this purpose only as a labelled display |
| Catalogue | Dataset discovery metadata | Keep for discovery. No weather values or forecast vintages |
| Local fixture | Invented member records | Keep for offline regression only. No real future coverage |

The [GEPS Datamart specification](https://eccc-msc.github.io/open-data/msc-data/nwp_geps/readme_geps-datamart_en/) documents runs at 00 and 12 UTC, leads every three hours through 192 hours then six hours to 384 hours. Monday and Thursday 00 UTC runs extend to 936 hours. These are forecast times, not release or arrival guarantees. The page has no verified publication date in this review. Direct opening failed, but its indexed official text was available. Its documented path is `https://dd.weather.gc.ca/today/ensemble/geps/grib2/{TYPE}/{HH}/{hhh}/`, with `raw` distinct from `products`. Example identifiers encode parameter, level, grid, initialization, lead and `allmbrs`. The 2010 example filename is not archive start evidence.

Do not infer an hourly 02 UTC value from this lead grid. Raw wind components require orientation and units. Derived wind maxima and accumulated precipitation describe intervals and cannot replace an instantaneous member wind. Cloud availability and exact field-specific cadence remain subject to parameter-table and decoder verification. WMS layer `GEPS.DIAG.24_PRMM.ERGE1` is a precipitation probability display, not member wind or cloud. Its populated time dimension and retention were not inspected. Catalogue and local fixtures have no release cadence, latency or physical horizon.

The [catalogue](https://open.canada.ca/data/dataset/6d9dd2f8-202e-58cb-a110-e2168832aacb), indexed metadata dated 2025-10-15, describes 20 perturbed scenarios and a control, and global coverage. Neither global coverage nor a nominal grid resolves coastal fog. The [change log](https://eccc-msc.github.io/open-data/msc-data/nwp_geps/changelog_geps_en/) dates the v8 upgrade to 2024-06-11 and an assimilation change to 2024-10-23. Preserve model version separately from dissemination grid. The earlier report's future REPS/15 km notice remains unverified here and is not evidence of a current endpoint.

## Historical forecasts and backfill

The [provider Datamart documentation repository](https://github.com/ECCC-MSC/open-data/blob/master/docs/msc-datamart/readme_en.md), checked today with publication date unspecified, describes about 30 days of retention dependent on disk space. Discover dated files under `https://dd.weather.gc.ca/YYYYMMDD/WXO-DD/`, then the GEPS subtree and exact file identifier. `/today` is a rolling pointer. HPFX is an alternative delivery of the same data with best-effort support, not independent history. No first or last populated timestamp or gap-free interval was verified. AMQP announces availability but does not provide an indefinite replay archive.

The [ECCC FAQ](https://eccc-msc.github.io/open-data/faq/readme_en/), checked today with publication date unspecified, describes a separate historical retrieval service and five-year forecast retention. It offers no online archive retrieval. Its posted charge is $118 per hour with a $118 minimum, currency not explicit in the inspected text. A request specifies model, forecast versus analysis, variables, dates, cycles, leads, domain, resolution and levels, with FTP delivery and billing details sent to dps-client@ec.gc.ca. A sample and estimate follow. No request was sent. GEPS-specific fields, member coverage, earliest/latest dates, missing runs, format and fees must be confirmed before commissioning. Five years is a policy, not a verified continuous GEPS inventory. This paid possibility does not create another verified route in routes.csv.

The service may retrieve or recreate data. Recreated forecasts, subsequent revisions, reforecasts used for calibration and historical observations are distinct from exact operational vintages. Even identical recovered bytes do not reconstruct our original receipt. Use backfills for explicitly labelled retrospective analysis unless contemporaneous availability evidence survives. No observation, nowcast or static edition is supplied by the member route.

Sarracenia is the preferred prospective retrieval client, followed by ecCodes/cfgrib for local GRIB2 decoding as in the [existing SDK comparison](README.md#sdks). Neither decoder supplies archival entitlement or receipt evidence. Historical service delivery has no verified dedicated SDK. The [ECCC licence](https://eccc-msc.github.io/open-data/licence/readme_en/) must be checked for the adopted files before retention or redistribution. Anonymous public documentation does not waive host storage, transfer costs or the historical service fee. Existing cost formulas remain applicable and rights are not newly certified here.

## Decision example and handoff

At the synthetic 2027-01-10 00 UTC decision, target 02 UTC, a January 9 12 UTC run brackets the target at leads 12 and 15 hours. The availability extension in [proof.py](proof.py) requires both valid times at St. John's and Whitbourne, member 7 and the same grid. Invented receipt at 23:50 makes the complete pair eligible as input to a separately specified interpolation, not an observed 02 UTC value. Missing receipt, a missing site, an old run, a probability image or wrong member blocks that comparison. Revision 2 received at 00:10 cannot alter the midnight result and becomes eligible only at the later cutoff. The original 18 UTC fixture remains an abstract contract example, not a documented GEPS cycle.

For #23 and #35 retain initialization, issue and publication when known, actual first complete receipt per object and required set, valid instants or intervals, field and units, model and grid versions, site extraction method, member, payload identity, decoder version, source URI, revision history and licence provenance. Preserve null publication separately from receipt. Record outages and incomplete slots. Reconsider member deployment after bounded decoder and field checks, receipt logging and rights review. Reconsider historical work only after GEPS-specific inventory and a separately approved estimate. An archive that lacks original availability remains unsuitable for strict departure replay.

Offline checks cover route parity and malformed recommendations, two-site completeness and cutoff stability. No dataset, endpoint payload, historical completeness, latency or skill was measured.
