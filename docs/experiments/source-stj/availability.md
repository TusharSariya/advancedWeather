# STJ availability review

Keep STJ as a candidate magnetic context source for #28, not as optical truth. Defer automated forecast use until issuance and replay metadata are verified. Checked 2026-12-21 using public documentation only. The [recommendations](dispositions.csv) cover exactly the four existing [routes](routes.csv). No provider payloads were requested.

## Forward coverage and delivery

| Route | Useful future information | Cadence and delivery | Recommendation |
|---|---|---|---|
| FDSN | None directly. X/Y/Z/F are observations, with minute UFX/UFY/UFZ/UFF and second LFX/LFY/LFZ/LFF channels | Sampling is not publication cadence. Initialization is inapplicable. Release schedule and delivery lag are undocumented in the checked guide | Keep for station magnetic context after metadata and rights validation |
| Hourly archive | None. X/Y/Z ranges, means, maximum rates and deviations summarize past hours | Derived from minute measurements each UTC hour, computed within 15 minutes after its end. That computation target is not a receipt guarantee | Historical only for provisional hourly covariates |
| Review forecast | Review covers the previous 48 hours. Forecast covers the next 24 hours in hourly ranges, using the largest X/Y component | Forecast initialization clock, update frequency, issue times and delivery lag remain unverified. Hourly valid steps do not imply hourly issuance | Deferred for automated future-window scoring |
| Local JSON | None. Invented provisional and final measurements | Fixture revisions and receipts only, no provider release cycle | Keep for offline regression tests |

The [magnetic data guide](https://www.spaceweather.gc.ca/data-donnee/geomag/sd-en.php), [hourly format guide](https://www.spaceweather.gc.ca/data-donnee/geomag/indices/si-hrinfo-en.php), [STJ product description](https://spaceweather.gc.ca/forecast-prevision/short-court/sfst-6-en.php?obs=STJ) and [observatory review/forecast explanation](https://spaceweather.gc.ca/forecast-prevision/short-court/sfst-5-en.php) all display modification date 2019-03-01. Original publication dates are not stated. The last page documents the 48-hour review and 24-hour forecast, not an archive guarantee. Its out-of-service notice for RES is a reminder to validate station coverage, not evidence of an STJ outage.

## Historical coverage and backfill

| Route | Retrieval path and identifiers | What history means and what is unknown |
|---|---|---|
| FDSN | [NRCan service](https://www.earthquakescanada.nrcan.gc.ca/fdsnws/) supplies dataselect miniSEED and station StationXML. Use ObsPy NRCAN with C2/STJ, explicit start/end, location and channel, as in the [contract](fdsn/README.md) | Past measurements and calibration epochs, not historical forecast vintages. Earliest/latest STJ timestamps, retention, gaps and preservation of provisional revisions are unverified |
| Hourly archive | Follow year directories described by the hourly guide, select STJ records and UTC date/hour. [Local reader](hourly/README.md) validates logical fields only | No confirmed directory base or byte framing for an executable backfill recipe. Earliest/latest available year and guaranteed retention are unknown. Archive values cannot establish original receipt |
| Review forecast | STJ description links separate Latest review and Latest forecast files | Latest links supply no documented as-issued archive route. Earliest/latest forecast vintages, retention and revision history are unknown. Do not substitute the past review for a forecast issued before that hour |
| Local JSON | [fixture.json](fixture.json), Python standard-library reader | Synthetic validity at 2027-01-09 23:00 UTC with invented receipts. No real historical coverage |

The FDSN service page gives no publication date. The magnetic guide warns of pre-1992 definitive-data spikes and offsets, changing magnetometers and changes in minute filtering. Those are quality and comparability caveats, not proof that STJ has complete pre-1992 coverage. R0 internet and R1/R2 satellite transmissions are alternate deliveries of measurements, not independent stations. A reconstructed or revised archive is useful for retrospective covariates but cannot recreate the version available before departure without retained receipt evidence.

Prune plots from numeric ingestion because they do not preserve the required measurement metadata. Keep them only for human context. Do not promote hourly summaries into second/minute waveforms or observations into a future forecast. Reconsider the hourly route for live context only after wire format, actual latency and rights are established. Reconsider automated forecast ingestion when a documented issue clock, payload schema, station coverage and durable vintage capture exist. No route is rejected for every purpose merely because evidence is incomplete.

## Rights and capture

The magnetic guide restricts third-party sale or distribution without written NRCan permission, requests attribution and a copy of publications, and directs commercial users to contact NRCan. Public documentation is not unrestricted reuse entitlement. No service price, guaranteed quota or paid tier was established. Retention permission and commercial eligibility must be resolved before collection. Existing [cost and SDK comparison](README.md#dry-cost-and-rights) remains a dry estimate. ObsPy retrieves FDSN data, while the hourly logical reader and JSON decoder do not prove remote wire compatibility. No dedicated review/forecast SDK was verified.

For authorized future capture retain product/service version, network, station, transmission location, component, units, calibration epoch, sample interval, quality and null flags, raw provenance and revision identity. Store measurement validity or forecast validity separately from forecast issue, provider publication and actual first complete receipt. Unknown issue/publication stays unknown. Members are inapplicable to these measurements. Associate the single STJ station with both illustrative site decisions without claiming measurements at Whitbourne. Preserve original and revised payload identities, never overwrite the departure record.

## Synthetic departure check

At 2027-01-10 00:00 UTC, or January 9 at 20:30 in America/St_Johns, both St. John’s and Whitbourne consider a 02:00 UTC target. The fixture's 23:00 STJ provisional X perturbation of 20 nT was received at 23:50 and can supply recent context. It does not predict either site's 02:00 optical outcome. A final 22 nT correction first received at 00:10 cannot alter the midnight decision. Missing receipt makes availability unknown. Wrong station, counts instead of nT, future measurement times and observations older than the illustrative two-hour context limit are excluded. The two-hour limit is a synthetic test policy, not a scientifically validated expiry rule.

[proof.py](proof.py) retains the existing native-contract tests and exercises these cases through [availability_check.py](availability_check.py). It tests route coverage and malformed recommendations as well as unchanged earlier decisions after a late revision. No real receipts, delivery latency or forecast skill were measured. Handoff to #28 and #50 includes the route recommendations and the missing forecast-vintage evidence. Future utility is bounded by a documented 24-hour hourly magnetic forecast, with issuance cadence and actual delivery still unknown.
