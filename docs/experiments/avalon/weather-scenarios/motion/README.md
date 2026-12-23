# Offline cloud-motion comparison

Issue #726, part of #695 (M5.6). Checked 2026-12-23 UTC. The synthetic update moved the upper-cloud feature one more cell east in ten minutes. Persistence held the feature at its last observed cell. The unchanged forecast had it one cell farther west. The destination's lower-layer forecast stayed fog-possible across all three branches.

## Synthetic replay

The [fixture](fixture.json) uses an 8 × 8 north-up flat grid with 5 km cells. A rigid L-shaped feature lies in an assumed 8 km upper layer. The synthetic geometry omits parallax and supplies no geographic registration. The existing [binary matcher](../../../m3/motion/README.md) requires a unique exact integer match on common quality support. For this experiment, the ACM-like binary mask uses synthetic quality 0 for usable and 1 for masked. C13, HT and any lower-layer retrieval are absent. The height is a fixture assumption.

The scans were acquired at 22:00 and 22:10 UTC on December 22 (18:30 and 18:40 NST). Synthetic release follows acquisition by ten seconds, with complete receipt at thirty seconds. At the 22:12 UTC cutoff, the scan ages are 12 and 2 minutes. At the shared 22:20 UTC validity, they are 20 and 10 minutes. The forecast horizon is ten minutes after the later scan and eight minutes after the decision. The assumed update expiry is 22:25 UTC, exclusive at both decision and target times. Branch weights are assumed scenario weights of 0.25 motion, 0.25 persistence and 0.50 unchanged. No weight was estimated from observations.

| Branch at 22:20 UTC | Expected upper cloud at (2, 3), (3, 3), (4, 3) | Observed |
| --- | --- | --- |
| Constant motion | Absent, absent, present | Absent, absent, present |
| Persistence | Absent, present, absent | Absent, present, absent |
| Unchanged | Present, absent, absent | Present, absent, absent |

These states describe one upper layer. The upper cloud at (4, 3) in the motion branch leaves its lower-layer observation unknown and returns `upper_cloud_occlusion`. The fixture's pre-existing lower-layer forecast still says fog is possible. The other cells have no independent lower-layer evidence. The observation ledger lists the first scan once for motion and the second scan once for motion and persistence. The synthetic unchanged forecast has no scan ancestry in this fixture. Forecast assimilation overlap has not been assessed for real models.

| Replay case | Expected | Observed |
| --- | --- | --- |
| Exact ten-minute pair | +1 east, 0 north on 16 support cells | +1 east, 0 north on 16 support cells |
| Duplicate of the second scan | Identical results, weights and ledger of two observations | Identical, two observations |
| Only the second scan, repeated or alone | Explicit gap and original forecast on all three cells | `missing_scan`, unchanged forecast, full weight on unchanged |
| Target equals expiry | Explicit gap and original forecast | `expired_update`, unchanged forecast, full weight on unchanged |
| Complete receipt one microsecond after cutoff | Explicit gap with no observation used | `not_yet_available`, unchanged forecast, empty ledger |
| Conflicting duplicate or fully masked scan | Explicit gap and original forecast | `conflicting_scene_identity` or `insufficient_valid_pixels`, unchanged forecast |

From the repository root, run the [replay](replay.py) and its checks using the Python standard library:

```sh
PYTHONPATH=poc/map/server python3 -B docs/experiments/avalon/weather-scenarios/motion/replay.py
PYTHONPATH=poc/map/server python3 -B -m unittest discover -s docs/experiments/avalon/weather-scenarios/motion -v
PYTHONPATH=poc/map/server python3 -B -m unittest discover -s poc/map/server/m3/motion -v
```

All six replay checks and three matcher regression checks passed. The JSON replay includes the paired, duplicate, missing and expiry results. It uses no provider reads or new acquisitions. Incremental spend was $0.

## Retained evidence and handoff

The [#466 retained samples](../../../m4/satellite/README.md) and [#705 point evidence](../../point-evidence/satellite/README.md) use native NOAA GOES-R ABI sweep-x ellipsoidal navigation. The C13 and ACM apparent footprints share the sampled fine grid. HT has a separate coarser footprint. Applying its nearest retrieval to the fine apparent point is a height assumption. That comparison uses 8.099, 9.377 and 8.653 km in chronological order, with unresolved height and parallax error. At the three sampled centers, C13 DQF 0 means good pixel, ACM class 3 with DQF 0 means cloudy with good quality, and HT DQF 0 means good height retrieval.

| C13 UTC acquisition interval | Age at complete retained receipt, from scan end |
| --- | --- |
| Dec 21 16:00:20.5–16:09:52.4 | 23 h 11 min 38 s |
| Dec 21 20:00:20.2–20:09:52.2 | 19 h 11 min 47 s |
| Dec 22 03:00:20.3–03:09:52.2 | 12 h 11 min 42 s |

The [native artifact](../../../24-native-scenes/native-evidence.json) supplies exact per-product scan, creation and receipt times. First provider release and per-pixel acquisition times remain unknown. The [#705 expiry metadata](../../point-evidence/satellite/retained-metadata.json) records cache expiry for the 16 UTC products at 15:21 UTC on January 21, 2027. This audit has no corresponding expiry metadata for the two other groups. Cache expiry governs retention and the fixture's five-minute expiry after forecast validity is a separate update assumption.

Adjacent retained scan starts are roughly four and seven hours apart. The archived receipts do not establish decision-time availability for a ten-minute comparison. The small St. John's sample leaves Whitbourne outside coverage. The [existing motion diagnostic](../../../m3/motion/README.md) is synthetic, and no qualified #25 real motion result was available in the local evidence. These checks leave the retained paired replay open.

For M5.6 and [#25](https://github.com/TusharSariya/advancedWeather/issues/25), the reusable handoff is the matched support, cutoff and expiry gaps, and per-observation ledger. A real comparison still needs a timely qualified pair, independent evidence for displacement and registration, comparable forecast cells and valid times, and independent lower-layer evidence. This fixture uses rigid translation and one forecast step. It does not measure cloud evolution, fog detection, forecast skill or trip outcomes.
