# Camera sector validation prototype (#39)

2026-12-22. Synthetic evidence only. No recordings, downloads, private data,
cloud requests or spend. Field validation remains open for #13.

Run `python3 -B docs/experiments/39-camera-validation/check.py` from the repository
root. The deterministic output is committed in [results.txt](results.txt).
[prototype.py](prototype.py), [fixture.json](fixture.json) and [check.py](check.py)
use only Python's standard library and the existing
[#38 manifest](../38-paired-camera-plan/manifest.json).

The prototype fits an equidistant fisheye radial scale and yaw to three synthetic
star controls, then projects two synthetic horizontal catalogue stars at exposure
start using explicit epoch and angular rates. Recovered yaw is 3 degrees, radial
scale 2 pixels/degree and maximum orientation residual below 1e-9 degrees. This is
an exact-model fixture, not an achieved camera accuracy. The sector is 60 degrees
wide and 40 degrees high. The proposed tolerance is 4 degrees (one tenth of the
smaller dimension); residuals above it are excluded. Production calibration also
needs roll, pitch, principal point and non-equidistant distortion, star identity,
held-out controls and boundary uncertainty. These are pending empirical gates.

The artificial catalogue is `synthetic-horizontal-v1`; it is not Gaia. A real
catalogue-to-epoch transformation, proper motion, celestial-to-horizontal rotation,
refraction, measured passband response and exposure-dependent completeness remain
pending. The executable fixture exercises epoch motion, sector filtering and
one-to-one nearest matching within 1 pixel. Its fixed selection requires synthetic-R,
magnitude <=5, gain 1 and 10-second exposure. Inputs outside that configuration
produce no expected stars and must not be interpreted as cloud evidence. Background
is 10 ADU/pixel, a synthetic digital quantity, not calibrated sky brightness.
Detection centroids are supplied synthetic measurements; image extraction and
physical limiting magnitude are not implemented.

## Fixture confusion and exclusions

| Synthetic truth | Predicted clear | Predicted obscured | Unknown |
|---|---:|---:|---:|
| clear | 1 | 1 | 0 |
| obscured | 0 | 1 | 0 |
| unknown | 0 | 0 | 3 |

COAST-A clear sector has 2 matches, 0 misses, 0 false detections. INLAND-B cloud
has 0/2/0; its deliberately disagreeing clear-labelled case has 1/1/1. Counts are
per case and sector in results.txt. All cells are low-sample (n<=3); labels were
independently specified fixture answers, not human testimony or held-out nights.
No observed confusion matrix, accuracy or calibration percentage is claimed.
Masked horizon, empty catalogue and offline camera have distinct exclusion reasons.
Dew, saturation, Moon glare, daylight, partial frame, obstruction, orientation error
and excessive clock offset are tested exclusions. Unknowns never become failures.

## Interoperability and handoff

The prototype reads #38 records without renaming their timing, pointing, sector,
exposure, health or outcome fields. It checks both exposure overlap and identical
target sectors, different site aliases, and midpoint separation plus the sum of
clock-error bounds <=2 seconds. The five existing manifest cases retain their
expected pairing status. Pair identifiability is not paired observing success.

For #2, `utc_start`/`utc_end` are valid time, `source_release_at` is release time
and `available_at` is complete local receipt. `pair` applies the same inclusive
receipt <= cutoff rule as the [cutoff implementation](../../../../poc/map/server/m3/cutoff/__init__.py).
Tests exclude missing receipt and receipt one second after cutoff, regardless of
an earlier exposure. This is a record-level adapter contract, not insertion into
#2's forecast-package store: camera packages and immutable decision persistence
remain unimplemented. Real receipt provenance and replay integration remain open.

#35 can join a restricted session via opaque `session_id`, `pair_id`, site alias
and UTC exposure interval; the tested redacted example is in check.py. Public
exports must omit coordinates and any reversible private alias mapping. Camera
only aurora detection remains a separate field from `visual_outcome=unknown`.
All-sky star counts cannot establish telescope seeing; `telescope_outcome` stays
unknown. No physical observer session or location was used.

Before field claims, obtain separately permitted paired recordings and independent
visual labels, freeze calibration on training nights, hold out entire nights, and
report disagreements by site, instrument and sector with counts and uncertainty.
Clock synchronization, dew diagnostics, lens calibration and measured detection
completeness require field evidence. Independent observer agreement, real Gaia
astrometry and real archive ingestion remain blocked. The synthetic gates pass;
none closes the field-validation requirement of #39 or the parent #13.
