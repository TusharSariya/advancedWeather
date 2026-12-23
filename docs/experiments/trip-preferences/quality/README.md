# Ordinary-session observing quality against home

2026-12-23. [Issue #730](https://github.com/TusharSariya/advancedWeather/issues/730) evaluates a synthetic v3 app preference score for an ordinary session. The independent arithmetic [fixture](fixture.json) contains one cloud-and-delay session and two shared scenario IDs with invented home and away scores. All inputs are simulated. There were zero downloads, paid requests, retained weather samples or observed nights.

## Calculation and handoff to M5.7.4

[`scoreTripQuality`](../../../../poc/map/server/avalon/trip_quality.mjs) takes already eligible, nonoverlapping intervals in UTC epoch milliseconds. The caller freezes target, equipment and method and prepares each plan over the same decision horizon after setup and access clipping. `hoursUntilStart` is the scheduled start minus the common decision time in hours. The caller supplies complete evidence for the scored session. An empty interval array represents a supported session with zero eligible minutes. Use missing score bounds for an unsupported session.

Each interval contributes its minutes multiplied by `(1 − effectiveCloud)^strictness`, `visibility`, `transmission` and `occupancy`. Those last three factors default to one when the caller intentionally supplies no such loss. All factors and effective cloud are in [0, 1]. Strictness is finite and nonnegative. Zero strictness disables the cloud preference penalty. Goal minutes must be positive, and the per-hour delay weight and hours until start must be nonnegative. The return value shows the factor and weighted minutes for every interval, total weighted minutes, the saturation factor `1 − exp(−weightedMinutes / goalMinutes)`, the delay factor `exp(−delayWeight × hoursUntilStart)`, and their product as the score.

M5.5 should identify whether `transmissionIncludesCloud` or `occupancyIncludesCloud` already accounts for the same cloud loss represented by `effectiveCloud`. Either flag suppresses the cloud-power factor. Both flags together are an invalid input because the remaining factors would still duplicate that loss. Transmission and occupancy terms may both contribute when they account for distinct effects. The fixture checks these conventions with 20% loss. Applying those flags to path-integrated or occupancy-resolved evidence still requires evidence that the factors represent distinct effects.

`compareTripQuality` pairs a candidate and home by `scenarioId` with one shared weight per scenario, following the [#34 paired comparison](../../34-paired-outcomes/README.md). Join `qualityScoreBounds` from the calculation onto the relevant rows by `planId` and `scenarioId`. Those bounds belong to the synthetic app score, displayed as a score on 0–1. The #729 `observation` and `qualityBounds` fields belong to the binary event evaluation and are separate. The v3 app score has no trip-success probability interpretation and has not been validated as resolved transmission.

A supported pair requires eligible rows and point preference scores on both sides. Each supported pair records the signed difference, positive part as gain, and negative part as positive regret. The supported means divide by supported weight and describe those pairs only. Excluded pairs retain their weight separately and contribute no feasible win. Unresolved pairs stay in the comparison weight. The reported signed difference bounds average over supported and unresolved weight. A missing score contributes [0, 1] on that side before differences are formed. A supported home-to-itself pair contributes zero difference, gain and regret. If any positive weight is unresolved or excluded, `improvesOnHome` is null. An unresolved result describes an evidence gap. A zero comparison weight leaves the bounds undefined, represented by null.

## Offline evidence

Run from the repository root.

```sh
node --test poc/map/server/avalon/test_trip_quality.mjs
python3 -B docs/experiments/34-paired-outcomes/check.py
```

The focused suite passed 7 tests. The #34 baseline printed both PASS lines. Expected and observed fixture results agree within `1e-12` when noninteger values are tested.

| Check | Expected | Observed |
|---|---:|---:|
| 20 minutes at 20% cloud, strictness 1 | 16 weighted minutes | 16 |
| Same loss carried by transmission or occupancy | 16 weighted minutes in each case | 16 in each case |
| Goal factor, delay factor and score for the fixture session | 0.550671, 0.740818, 0.407947 | 0.550671, 0.740818, 0.407947 |
| Equal weights with differences +0.6 and −0.6 | gain 0.3, regret 0.3, difference 0 | gain 0.3, regret 0.3, difference 0 |
| Home against itself on supported pairs | regret 0 | regret 0 |
| One missing home score | one unresolved weight, bounds [−0.1, 0.4], improvement unresolved | one unresolved weight, bounds [−0.1, 0.4], improvement unresolved |

The remaining tests check nonuniform and zero weights, hard exclusions, unresolved eligibility, independence from binary labels, overlap, duplicate scenario-plan rows, inconsistent weights and invalid inputs. There are no held-out dates or measured skill estimates. Integrated attribution of physical losses and assessment against observed sessions remain open.
