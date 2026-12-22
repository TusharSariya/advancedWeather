# Synthetic cloud displacement (#376)

Evidence date: 2026-12-22. Python 3.15.2, standard library only. These are local synthetic binary masks, not imagery or measured forecast skill. Scope is the synthetic experiment; real navigation remains unverified.

## Inputs and procedure

[fixture.json](fixture.json) contains two 8 × 8 masks with an L-shaped cloud patch moved two cells east, ten minutes apart. Index x increases east and y north. The illustrative projection is flat with 5 km cells. Quality 0 means valid solely for this fixture. Issue, complete receipt and observation validity remain separate; compare validity times only after both complete receipts and issues are available at the cutoff. This follows the [scan-index evidence](../scans/README.md); it does not alter that contract. Cutoff 2026-12-22 22:12 UTC is 18:42 in America/St_Johns.

The [implementation](../../../../poc/map/server/m3/motion/__init__.py) searches integer offsets from -2 to +2 in both directions. It uses a fixed central 4 × 4 support, filtered by the first mask quality and by second-scan quality at **every** candidate location. Thus changing overlap cannot make a shift appear better. Require at least 12 common valid pixels, both clear and cloudy input values, and one unique exact binary match. These are experiment assumptions, not tuned operational thresholds. No interpolation, periodic wrap or future extrapolation is used. Missing scans, receipt, incompatible projections, unexpected intervals, low support and ambiguous matches withhold motion.

## Reproduce and actual results

From a clean checkout at repository root:

```sh
PYTHONPATH=poc/map/server python3 -B -m unittest discover -s poc/map/server/m3/motion -v
```

All three test methods pass. Expected and actual displacement is (+2, 0) cells over 600 seconds with 16 matched support pixels. Stationary control is (0, 0); reversing the spatial pattern while retaining increasing times gives -2 east cells. Missing scan, five-minute gap, incompatible projection, invalid quality, absent receipt and receipt after cutoff each withhold motion. Uniform masks withhold as ambiguous. The measured offset is a retrospective displacement, not a forecast, cloud probability or accuracy statistic.

Apply the result to the [#24 navigation diagnostic](../../24-satellite-alignment/README.md)'s overhead and assumed eastward 10-degree sightline using an explicitly synthetic observer at grid (2, 3). Overhead second-scan (2, 3) corresponds to first-scan (0, 3). At assumed height 1 km, the eastward horizontal range is 5.671282 km, giving second-scan x=3.134256 and first-scan x=1.134256. At 2 km the range doubles to 11.342564 km and coordinates become x=4.268513 and x=2.268513. The translation stays two cells; the sampled line of sight moves with height. These are fractional coordinate mappings, not interpolated cloud classifications. The function reports whether coordinates lie inside the pair. Public St. John's and Whitbourne anchors are contextual only; this artificial grid has no verified geographic registration.

## Handoff and limitations

M3.3.3 can consume status, signed cell offsets, elapsed seconds, support and scan identities; withheld results must not be turned into zero motion. Unknown is distinct from stationary. Height is an assumption, not a retrieval; flat-layer geometry ignores refraction, curvature and satellite parallax. The #24 observer-direction geometry does not validate native ABI navigation. Actual pixel spacing, registration, quality semantics, evolving/deforming cloud, timing uncertainty, cloud layers and independent displacement truth remain unverified. The narrow exact-match search deliberately abstains for nonmatching patterns; it is not a general optical-flow algorithm. No calibrated confidence or observing success claims are made.

Usage: zero external requests, zero downloaded bytes, $0 spend, no refresh or deployment. Small synthetic fixtures and code are retained indefinitely in version control; intermediate computations remain in memory. No real imagery or private data was used.
