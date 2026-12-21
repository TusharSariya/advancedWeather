# Synthetic Jupiter trip replay

Issue #211 provides a deterministic offline comparison for #11 and #36. Run from the repository root after activating a Python 3.13 environment with [the pinned reader dependencies](../15-ensemble-reader/requirements.txt) already installed.

```sh
python -B docs/experiments/jupiter-trip-replay/check.py
python -B docs/experiments/jupiter-trip-replay/replay.py
```

The first command verifies the entire comparison against [expected.json](expected.json), including two independently generated Zarr reads. The second prints the machine trace to standard output and a human-readable comparison to standard error. No network connection is permitted during replay.

| Option | Usable minutes | Ten continuous minutes |
|---|---|---|
| Home | 20 | Pass |
| Leave immediately | 20 | Pass |
| Leave 15 minutes later | 5 | Fail |

An additional 15-minute drive delay also yields five minutes. Returning by 23:25 Newfoundland time cuts the away session off at 22:00, losing the whole gap. Closure rejects the destination. Unknown access and missing sightline evidence require confirmation. The nominal trip provides zero additional usable minutes.

All weather, access, horizon and travel conditions are synthetic. The January Jupiter tracks come from the retained #18 comparison. The #21 analytic mask is applied to both illustrative sites, with no claim of local terrain validity. Visibility between the 01:30 and 02:00 track samples is assumed for this fixture. Interpolation error and actual obstructions remain unverified. The telescope goal uses #19 continuous duration semantics and a synthetic detectable-planet condition, with no claim about resolved planetary detail.

The full #15 reader produces 768 rows across both sites, all 64 members, two valid hours and three fields. The adapter maps December 20 10:00 UTC to January 10 00:00 UTC by a constant offset applied to run, release, receipt and validity. Original timestamps and selected grid coordinates remain in every row. The reader's synthetic availability is used as complete receipt. Hourly member values remain provenance inputs. The separate stipulated clear interval supplies minute-level visibility. No weather threshold or interpolation invents visibility from those values.

#16 selects the immutable snapshot available at cutoff. Changing a revision received at 00:10 leaves that selection unchanged. The separate #34 grouped 100-scenario fixture preserves weights and produces 43 joint successes, 24 rescues, nine losses and 24 joint failures, with 67 away and 52 home successes. It has no mapping to the 64 ensemble members. Tests cover unknown outcomes and splitting weights.

#33 routing.evaluate is called directly with its retained fixture options and the intersected visibility and access states. Real panorama validation and actual access remain unverified and deferred. They are outside the M1 release requirements. Each option also carries separate exact-site PVGIS coarse terrain angles and margins from #21. Those computed margins retain unknown local obstruction, actual clearance and access, and unverified observer height compatibility. They do not determine the synthetic usable intervals or validate a panorama. No measured skill, calibrated probability, field observation or safe-travel claim follows from these results.

The trace schema exposes `options`, `cases`, `decision_utc`, `timezone`, and synthetic evidence labels for the local prototype. Each option includes departure, readiness, latest end, usable intervals, minutes, success, access and reason. Null success or minutes means unknown evidence. [manifest.json](manifest.json) pins each consumed input with SHA-256 and refuses altered inputs. The expected output stores a digest of all 768 member rows to avoid repeating their complete contents. The replay command emits every row.
