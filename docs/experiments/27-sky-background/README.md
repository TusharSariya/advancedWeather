# Sky background experiment (#27)

## Current provider-data status (2026-12-22)

Under [ADR 0002](../../decisions/0002-provider-fidelity.md), calibrated camera frames, held-out nights and measured forecast skill are optional future research, not release gates for this context feature. The historical proposal below remains unchanged as research history; its empirical gates do not define current completion.

**#27 remains open for genuine input coverage and integration.** No genuine Moon, snow or aerosol receipts at the forecast hours are exercised by this experiment. Existing arithmetic cannot establish provider capture, decoding, map rendering or disconnected replay. No provider requests or downloads were made for this revision; cost is $0.

| Current acceptance | Evidence and remaining work |
|---|---|
| Fixed target/equipment, two bearings, Moon/snow assumptions | Eight local fixture checks include two explicitly invented directional baselines with unchanged SNR instrument/target settings and varied lunar/snow terms. These test arithmetic only; directional provider coverage is still missing. |
| Missing, masked or invalid context stays unknown | Cloud-obscured snow and missing aerosol retain named unknown flags. Nonfinite, boolean and nonnumeric corrections also become unknown; invalid static backgrounds are rejected. Missing/invalid lunar geometry cannot silently mean no Moon. |
| Source, coordinates, UTC/local time, receipt, units and quality | Still missing the integrated records from #26, #3 and #4 and genuine snow/aerosol inputs. This script consumes invented instrumental corrections; it is not a provider decoder or UI. No conversion from satellite radiance to optical background is established. |
| Gap-filled age and replay | Require original acquisition time separately from release, availability and receipt; a gap-filled value must retain original age and mask. No corresponding genuine record is available here, so this acceptance remains open. Local fixture reruns do no network I/O but do not prove provider-cache replay. |

Handoff to parent #7 and release verification #474/#475: obtain and trace permitted provider inputs through the actual context display, including the missing-input and gap-filled cases. Keep raw provider quantities and units distinct from these invented camera-background corrections. Do not require new camera observations or claim calibrated brightness/probabilities from this report.

## Historical research proposal

2026-12-22. **Design and synthetic executable proof only.** No permitted calibrated frames were provided or collected; real sample count is zero. No measured bias, accuracy, correction benefit or calibrated probability is established. All empirical acceptance gates remain outstanding. This local report hands a proposed camera-background interface to #7, not evidence of telescope stability or visual detectability.

## Inputs and dependencies

Use the existing [landscape](../../research/landscape.md), [atmosphere](../../research/atmosphere.md), [celestial](../../research/celestial.md), [architecture](../../architecture.md) and [experiment guidance](../README.md). Their source audits retain their original dates. No external reference was fetched or newly verified. #26 must supply directional artificial-light estimates with units, passband, uncertainty and exclusions; #3 must supply Sun/Moon/target tracks including lunar phase and target separation; #4 must supply local horizon profiles and uncertainties. These integrated inputs are not exercised here: synthetic values stand in for them. A satellite light proxy cannot be treated directly as measured optical sky radiance.

Cost: zero remote requests, downloaded bytes, refresh jobs or cloud retention. Fixture data are invented and contained in [check.py](check.py); no coordinates, images or private logs are included.

## Frame selection and reference

Proposed reference is a fixed ideal 500–600 nm top-hat passband on one reference instrument, reported as detected electrons per second per square arcsecond. This is an instrument-relative radiance proxy, not an absolute physical radiance. Record the actual filter transmission and full optical/sensor response before using real frames; reject cross-filter pooling without a measured color transformation. Choose one stable instrument configuration for the initial comparison.

For each frame retain site alias, sector footprint and angular area, UTC exposure start/end, night group, filter and response version, gain in electrons/ADU, camera mode, aperture, focal length, pixel scale, exposure, sensor temperature, throughput version, calibration IDs, masks, robust background and uncertainty. Keep source release, first actual availability and valid interval separately for every predictor; historical predictions use only versions available at the decision. Any ensemble extension preserves family/run/member across sites and time.

Subtract bias and exposure/temperature-matched dark signal, apply normalized flat field, convert ADU to electrons and divide by exposure and pixel solid angle. Mask bad/saturated pixels, stars and extended objects, satellite trails, flare and residual vignetting. Estimate background from matched blank-sky sector patches using a robust median and retain patch dispersion plus correlated calibration uncertainty. Do not fit away real sky gradients as if they were flat-field artifacts. Reject frames with unresolved flat gradients, nonlinearity, unknown gain, shutter/exposure errors or inadequate blank sky; retain an unknown label and exclusion reason. Do not label a missing or rejected frame as a dark sky or failed observation.

Select dark and moonlit observations of the same sector at comparable target elevation, season, filter, exposure and camera settings. Preserve cloudy and snowy strata instead of selecting only clear successful images. Keep the Moon-to-sector separation and Moon visibility at its own azimuth, not the target's horizon angle. Retain matched-sector IDs and record unmatched samples separately.

## Feature table and proposed comparisons

| Feature | Units/representation | Handling |
|---|---|---|
| Static directional lights | reference e-/s/arcsec² after local conversion | Baseline includes instrument/reference dark-sky level; no lunar correction inside #26 input |
| Twilight | Sun altitude degrees and sector separation degrees | Add separate trained twilight response; exclude unsupported bright twilight |
| Moon | altitude, phase, separation degrees; ridge clearance and uncertainty | Separate direct visibility from diffuse atmospheric scattering; ridge occultation does not remove all lunar sky glow |
| Snow | fraction/age/quality | Cloud-obscured snow is unknown, never zero |
| Cloud | fraction/type/height/quality | May scatter artificial light or attenuate illumination; fitted sign is not predetermined |
| Humidity | relative humidity percent, age | Proxy only; do not equate surface humidity with column extinction |
| Aerosol | optical depth, wavelength, quality/age | Missing/stale retrieval uses declared baseline, flagged unsupported correction |
| Target transmission | dimensionless 0–1, separately estimated | Attenuates object signal; never subtract from sky background |

Compare M0 static alone, then M1 twilight, M2 lunar, M3 snow, M4 cloud, M5 humidity, M6 aerosol in that fixed order. Also remove each term from the full model to expose ordering/confounding. Fit coefficients and any interactions on training nights only with nonnegative final backgrounds; do not assume every added term improves predictions. A lunar term is applied once; an input already lunar-corrected must be rejected or converted to a documented non-lunar baseline before composition.

For unavailable predictors, omit that correction and emit a named baseline flag. Report that prediction in a missing-input stratum with uncertainty unquantified until residual evidence exists; abstain from precise uncertainty or transfer claims. Unknown ridge clearance requires an interval spanning visible/hidden Moon cases. Stale thresholds must be preregistered per provider before real replay, not inferred from future outcome quality.

## Validation method and outstanding gates

Before inspecting outcomes, freeze a manifest splitting entire nights into training, uncertainty-calibration and later held-out evaluation groups. Instrument bias/dark/flat frames are calibration assets, never validation sky frames. Keep paired sectors from one night in one partition; shared calibration uncertainty remains correlated. Freeze transforms and model choice before evaluation. Also hold out sites/instruments when sample support permits. Report dates, counts of independent nights and frames, exclusions and missingness for each stratum.

Report measured and predicted backgrounds per matched sector in the same reference unit, signed bias = mean(prediction − observation), MAE, and paired change in MAE against M0. Bootstrap whole nights for uncertainty, retaining all within-night sectors. Report every incremental model including regressions; insufficient independent nights means inconclusive. Synthetic metrics below test arithmetic only and are not held-out performance: no fitted model, calibration split or real night exists here.

| Acceptance gate | Current evidence | Remaining empirical work |
|---|---|---|
| Comparable moonlit/dark sectors, observed versus predicted, count/bias/MAE | Two invented sector-A labels and calculated errors | Permitted calibrated frames and real matched-sector measurements; real n=0 |
| Ridge Moon, missing aerosol, obscured snow | Executable synthetic branch checks | Validate diffuse scattering and uncertainties against observations |
| Held-out nights, separate calibration, incremental benefit | Split protocol and seven arithmetic comparisons | Freeze actual dates/manifest, fit on training, calibrate uncertainty, score held-out nights; benefit unknown |

## Two extended-object calculations

Assume a 0.20 m aperture, the reference filter, fixed throughput 0.5, 300 s single exposure, 1 arcsec/pixel and a uniform 100 arcsec² target aperture (100 pixels). Invented target surface brightness is specified in instrumental units as 0.2 detected e-/s/arcsec² before atmospheric attenuation; no magnitude zero point is claimed. Read noise is 3 e- RMS/pixel and dark current 0.01 e-/s/pixel. Treat background estimation as effectively noiseless for this illustration; real finite background regions and calibration covariance add variance.

For transmission T and background B, S = 0.2 T × 100 × 300; sky = B × 100 × 300; SNR = S / sqrt(S + sky + 0.01 × 100 × 300 + 100 × 3²).

1. Invented dark case: B=1, T=1, S=6000 e-, sky=30000 e-, variance=37200 e-²; SNR≈31.109 and target/sky contrast=0.2.
2. Invented bright/hazy case: B=3, T=0.8, S=4800 e-, sky=90000 e-, variance=96000 e-²; SNR≈15.492 and contrast≈0.0533. The signal reduction and added sky are distinct effects.

Transfer requires measured passband/throughput/color response, gain, pixel solid angle, flat-field performance and noise covariance. Different target spectra, narrowband filters, angular scales and instruments need separate validation. Neither example constrains tracking, seeing or telescope stability.

## Rerun

Run `python3 -B docs/experiments/27-sky-background/check.py` from the repository root. Eight checks should pass. The seven stages have synthetic MAE 1.10, 1.05, 0.55, 0.45, 0.30, 0.25, 0.10 in reference units (n=2 each), with equal negative signed bias. Synthetic full predictions are 1.0 and 3.0 versus invented labels 1.1 and 3.1. Missing aerosol plus cloud-obscured snow returns 2.5 with two explicit baseline flags. These hand-selected increments demonstrate reporting machinery, not scientific improvement. No acceptance checkbox is empirically satisfied by this run.
