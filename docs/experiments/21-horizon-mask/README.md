# Synthetic 360-degree horizon prototype

Dated 2026-12-21. Refs #21, parent #4. This is an independent fixture experiment, not a verified mask for an eastern Newfoundland site. #20 is complete and #3 integration remains pending: continuous terrain along bearings and an aligned panorama are missing. Final integration and real field validation are pending. #193 and #194 supply real site-specific computed Jupiter tracks and independently masked, aligned elevation windows, respectively. Source evaluation belongs to #199 and is not attempted here.

Run from the repository root, using Python 3.9 or newer and no dependencies:

```sh
python3 -B docs/experiments/21-horizon-mask/prototype.py
python3 -B docs/experiments/21-horizon-mask/checks.py
python3 -B docs/experiments/21-horizon-mask/upstream.py
```

The first command deterministically regenerates [mask.csv](mask.csv) and [intersections.csv](intersections.csv) from [prototype.py](prototype.py) and [targets.csv](targets.csv). The second runs nine test groups including rejection cases. Cost: zero service requests, downloads, or cloud spend; fixtures are committed indefinitely. No coordinates identify real observing sites, and no imagery or access claims are included.

## Model and interface

All distances and heights are metres; all angles are degrees, true azimuth clockwise from north. Synthetic x points east and y north. Objects are circular angular footprints with constant synthetic obstruction height. The observer's ground datum and object datum must match; only the explicitly supported synthetic-level reference is accepted; absent, empty, unknown or mismatched references raise an error, with no guessed conversion. Heights in this fixture are already relative to an instrument at synthetic level zero. Real integration must convert absolute surface and ground heights to a common vertical datum, then subtract ground plus instrument height. That upstream conversion is not implemented.

The ray tracer samples level ground at 1 m spacing to 100 m, 10 m spacing to 1 km and 100 m spacing to 10 km. Exact object-center distances supplement that grid so the small synthetic tree and ridge cannot be skipped radially. It maximizes atan2(relative height, horizontal distance). The full table has 360 integer bearings plus 12 samples at and around analytic object edges. This edge refinement relies on known fixture footprints; it is not evidence of resolving unknown raster ridges. Source and controlling distance accompany each nominal angle. Ground distance uses zero as a sentinel for an unbounded level-ground baseline, not a measured obstruction.

Low/high bounds maximize candidate angles independently after perturbing object height by ±0.5 m and radial distance by ±1 m. These are deterministic sensitivity bounds, not confidence intervals. Separate 3 m observer moves and leaf-on/off scenarios represent horizontal location and canopy sensitivity; they are not folded into a claimed probability. Canopy transparency is not modeled. Missing coverage overrides any visibility result to unknown, even when known obstructions exist. Water must be explicitly classified and uses a geometric sea horizon; missing land never becomes water.

The optional curved branch subtracts d²/(2R), a local tangent approximation over the fixture's 10 km range. The sea helper uses exact spherical dip -acos(R/(R+h)), with chosen R = 6,371,000 m. Both mask and supplied target altitudes are geometric and unrefracted. No physical refraction model is fitted or implied; real apparent target tracks require an agreed convention and sensitivity scenarios before integration. Circular interpolation bridges 359°/1° and propagates unknown endpoints. Only interpolate resolved smooth intervals: interpolating across a tree edge could fabricate clearance. Target evaluation uses direct rays rather than interpolation.

For extended targets, a disk clears only if its lower limb exceeds the upper horizon bound, and is hidden only if its upper limb lies below the lower bound. Other cases are partial-or-uncertain, with equality conservatively included. This vertical limb test assumes horizon height constant across the disk width. Real disk intersection over a narrow obstruction needs sampling across the entire disk; that integration remains pending.

## Acceptance evidence

| Check | Observed fixture result | Status |
|---|---|---|
| Ridge +10 m at 100 m, flat/unrefracted | 5.710593°; 5° hidden and 7° clear | Pass |
| Flat sea at 2 m and 10 m | -0.045399° and -0.101516° | Pass |
| North bearing wrap | 359° and 1° give equal ridge elevation; interpolation at 0° agrees | Pass |
| Missing tile | An 80° target remains unknown; missing interpolation endpoint remains unknown | Pass |
| Tripod shifted 3 m east | At bearing 45°, 5° target changes from hidden to clear | Pass |
| Leaf sensitivity | Reduced tree height lowers its horizon | Pass |
| Datum consistency and invalid input | Mismatched datum, nonpositive distance, negative sea height/disk radius rejected | Pass |
| Angular uncertainty and extended disk | 5.71° center with 0.27° radius is partial-or-uncertain | Pass |
| Distinct site/time tracks | Two synthetic positions, three UTC timestamps; six explicit results | Pass as synthetic interface example |
| Oriented panorama angular residuals | Permitted dated candidates found, independent camera position and true-north calibration unresolved | Field validation pending |

The tracks are invented geometric samples, not calculated celestial positions or site-independent copies claimed as real tracks. Both sites share the same UTC comparison window, with a 3 m position difference. UTC timestamps are authoritative; local presentation would use America/St_Johns (these samples span 16:30–16:32 local). The example does not score travel feasibility or camera, visual or telescope success. No weather/cloud obstruction is included.

## Handoff and panorama protocol

For #10 and #7, consume the nominal angle, lower/upper envelope, controlling source/distance and coverage flag only as an experimental interface. For #4 integration, extend #20's existing aligned windows to continuous bearing coverage with verified water classification; integrate #18's existing site tracks and convention into the full #3 geometry handoff. Re-run over actual instrument positions with data resolution and coverage budgets recorded. These synthetic checks do not complete either dependency or authorize closing #21.

A future permitted panorama comparison must record capture date/time, instrument position and height, seasonal canopy state, projection/lens calibration, true-north alignment method and alignment uncertainty. Extract observed horizon angle by bearing and report residual = predicted minus observed, with coverage and uncertainty for each bearing; summarize count, bias and absolute residual quantiles separately for terrain and canopy. No residual values are invented here. Real panoramas and private locations remain outside version control unless explicitly cleared.

Context: [landscape research](../../research/landscape.md) and [orchestration runbook](../../orchestration.md). This experiment introduces no provider and makes no source-coverage claims.

## Existing upstream evidence (offline integration illustration)

[upstream.py](upstream.py) reads [#18 tracks](../18-jupiter-track/tracks.csv), preserving every site, UTC, azimuth, elevation and AIRLESS convention in [upstream-intersections.csv](upstream-intersections.csv). These are actual computed site-specific Jupiter tracks from the merged experiment, not field observations. Each is intersected with the same explicitly synthetic mask as an interface demonstration. Results do not establish actual visibility at either site. The original synthetic targets remain separate.

The same script reads [#20 observed windows](../20-elevation-coverage/observed.json), checks paired CRS and full/window transforms, then requires both independent masks at each position. It confirms 363 paired-valid and 1452 unresolved positions across 15 paired windows. This validates stored window structure and mask evidence only, not accuracy or continuous bearing coverage. The sampled western alternative is not Whitbourne and is never assigned to the Whitbourne target track. Product datum and acquisition interpretation remain as documented in [#20 report](../20-elevation-coverage/README.md). Real terrain-to-track integration still requires matching observer coordinates and continuous rays; an independently aligned panorama remains unavailable. See the [dated candidate investigation](panorama.md) and [retrieval record](panorama-retrieval.json).

## Exact-site coarse geometry

The [coarse terrain comparison](coarse.md) now joins both exact demonstration coordinates to #18 tracks. It preserves unresolved local clearance, observer-height compatibility and access. The owner deferred panorama validation beyond M1. Its absence no longer blocks that release, while actual field validation remains pending. The synthetic mask above remains the simulated local-obstruction input.
