# Instrument availability for the pilot

Checked 2026-12-21 for #96. Keep the manual synthetic baseline and defer device acquisition until models, clocks and calibration are established. These five local routes provide observations, not forecasts, nowcasts or event predictions. None supplies a forecast lead, valid step, initialization cycle or future release schedule. Prune all five from the two-hour forecast input list while retaining their distinct observational purposes. No real site coverage is established.

## Route decisions and time coverage

| Route | Recommendation and purpose | Cadence, delivery and backfill |
|---|---|---|
| Manual JSON v1 | Keep as a synthetic visual-report baseline | Operator-entered observation interval and first receipt. No scheduled issuance or measured lag. Backfill only from retained original versioned JSON records with Python json. |
| Camera FITS, device unknown | Deferred for camera detection | Exposure interval and file completion depend on the unidentified camera. No fixed frame cadence or delivery guarantee. Read retained FITS HDUs with Astropy fits.open and preserve headers, masks and exposure metadata. |
| WeeWX 5.1 candidate | Deferred for local weather context | Archive interval and hardware delivery depend on configuration. Query a retained read-only SQLite snapshot using sqlite3 and dateTime bounds, retaining interval and usUnits. Daily summaries are not original interval records. |
| SQM-LU 20260924 | Deferred for sky brightness | Serial command/response acquisition, not forecast issuance. Reading integration and host polling determine resolution. Recover only retained raw responses and host receipt logs, using the documented UDM export or the local synthetic serial reader. |
| Telescope FITS, device unknown | Deferred for telescope image quality | Exposure, processing and completion timing are device-specific and unknown. Backfill retained original HDUs and processing/calibration versions with Astropy. A processed statistic cannot certify visual success. |

The [five recommendations](dispositions.csv) join exactly to [existing routes](routes.csv). Reconsider each device after a permitted interoperability trial establishes UTC intervals, health, calibration, stable identity and first complete receipt. Reconsider manual priority if structured device records demonstrably improve its observational purpose. This is a planning priority, not live access approval.

## Dated primary evidence and limits

The [Astropy FITS guide](https://docs.astropy.org/en/stable/io/fits/) retrieved 2026-12-21 identifies v8.0.3 and documents HDU headers and arrays. Page publication date is not stated. It establishes a file reader, not a camera or telescope acquisition service. Neither hardware format compliance nor exposure cadence follows from reader support.

The [WeeWX 5.1 database guide](https://weewx.com/docs/5.1/custom/database/) retrieved 2026-12-21 documents configurable archive schemas, unit conversion and rebuilding daily summaries. Page publication date is unstated. Schema changes and reconstructed summaries must be versioned separately from original archive records. Installation start, end, retention, missing intervals and historical schema transitions are unknown here.

The [Unihedron SQM-LU manual](https://www.unihedron.com/projects/darksky/cd/SQM-LU/SQM-LU_Users_manual.pdf) retrieved 2026-12-21 is version 20260924, dated 24 September 2026. It documents serial readings and UDM. Response fields include brightness, frequency, period and temperature, but no UTC acquisition timestamp. A receipt cannot establish exposure start. Firmware and device identifiers must be pinned before use. No public historical archive or forecast service is established by this manual.

For every route, earliest and latest actual observations, archive completeness, retention duration and gaps are unknown. There are no historical forecast vintages to backfill. A software/manual edition date is not the beginning of observational coverage. Manual v1 is a local synthetic proposal dated 2026-12-21. Copies, later calibration, revised FITS reductions, imported weather records and reconstructed logs can support retrospective analysis only unless original availability evidence survives. They do not recover an original receipt or prove exact replay.

All access is local. No remote SDK, authentication tier, public endpoint or service entitlement is claimed. Hardware, disk, compute and operator costs remain unknown as in the [dry estimates](README.md). Software licences do not grant publication rights for images or private logs. Capture needs owner consent and bounded retention before real work. No downloads, installations, device calls or spending occurred.

## Midnight decision and preserved evidence

For the synthetic decision on 2027-01-10 at 00:00 UTC, target 02:00 UTC, the proof places separate fictional device records at St. John's and Whitbourne. Both intervals end at 23:59:30 and first complete receipt is 23:59:40. These qualify only as recent context at midnight. Neither is evidence of conditions at 02:00. The local test uses a five-minute freshness limit as an illustrative policy, not an instrument specification or measured skill result.

The [offline check](availability_check.py), invoked by [proof.py](proof.py), excludes missing receipt and a revision received at 00:10 from the original decision. A separate revision received at 00:01 is selected at that later cutoff without rewriting midnight. The 00:10 correction is already too stale for this illustrative current-context policy. An hour-old interval, wrong site, wrong device, wrong measurement, failed sensor or unknown calibration yields no usable observation. Missing primary data cannot turn camera detection into visual success. A manual fallback would need its own timely visual observation and cannot fill the camera record identity.

Record raw device and host clocks, UTC correction and uncertainty, observation start/end, original payload identity, units, device/site/measurement, health, calibration and processing revision, first complete receipt and each subsequent revision. Issue/release is unknown or inapplicable for these observations and must not be invented from acquisition time. Ensemble member is inapplicable. Keep unknown values separate from failures. Preserve historical originals before recalibration.

Hand off to #38 and #39 the observational-only boundary, five route dispositions and replay checks. Reopen future prediction only with a separately evidenced forecasting method and validation scope. Public documentation and synthetic tests do not establish field coverage, transport latency, calibration or forecast skill.
