# Adaptive policies and the value of a recheck

December 23, 2026 · [Issue #747](https://github.com/TusharSariya/advancedWeather/issues/747) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

The offline replay compares a frozen contingent policy against fixed continuations at the same stop and against the best original action. All results below use synthetic inputs. Provider requests, bytes and spend were zero.

| Synthetic joint model | Best fixed at the stop after waiting cost | Contingent at the stop after waiting cost | Gain at the same stop | Gain over fixed A at the original decision |
|---|---:|---:|---:|---:|
| I | 0.40 | 0.40 | 0.00 | −0.10 |
| II | 0.40 | 0.65 | +0.25 | +0.15 |

Both models come from the [#735 tables](../../../avalon-recheck/switching/README.md). They have the same marginal calibration and Brier losses. Each fixed continuation incurs the same 0.10 wait cost as the contingent policy. Original A scores 0.50 without that cost. The pooled paired margin over original A spans [−0.10, +0.15] across the declared cases. The shared calibration evidence alone leaves the sign unidentified.

In the [red/blue commitment fixture](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646097), the always-risky policy has worst-case value 0.50. For either colour, one model gives the risky branch zero conditional value while the fallback guarantees 0.40. The predeclared rule equivalent to conditional maximin replanning therefore earns 0.40. Each one-colour risky rule has value 0.70 in one model and 0.20 in the other. Strict paired comparison abstains. The replay scores those executable rules as supplied. The fixture uses the conditional calculations to justify the replanning rule in advance.

In a separate outage fixture, a late revision leaves the original snapshot in force. An absent update and an observed loss of a route also take the common abort. Each abort incurs 15 minutes of approach driving, six minutes of stationary delay and 30 minutes of return driving. At one quality unit per hour of driving or waiting, each branch scores −0.85 against home. Changing an unseen late revision or swapping hidden outcomes leaves the chosen action unchanged. The contingent branch and the same fixed action share any unknown quality, so their paired difference can be exactly zero even with unresolved outcomes.

## Callable handoff for #794 and #749

Call `replay_adaptive(cases, stop=..., fixed=..., originals=..., rules=..., home=..., prices=...)` in [v4_adaptive.py](../../../../../poc/map/server/avalon/v4_adaptive.py).

- Describe one common qualified stop using `Stop`, with a redacted location label and offset-aware decision, occupancy, recheck and return-deadline clocks. A home recheck can use a zero-drive approach. `fixed` lists all qualified stop continuation IDs including the unconditional abort. `originals` lists the declared feasible pre-recheck choices including home. Use the same event window and hard constraints across these alternatives. Precompute each action's outcome on its actual observing schedule, including missed opportunities, setup and pack-up.
- For each named structural hypothesis, supply an `AdaptiveCase` containing a [#744 joined world table](../worlds/README.md) with complete rows for the original and fixed action IDs. Preserve common unknown IDs and mass constraints. Provide original #745 burdens and one `Recheck` per full world key. Each recheck carries only [#734 `Replay.history`](../../../avalon-recheck/histories/README.md) at the shared cutoff or `None` for an outage. Supply the approach drive and each continuation's onward drive, return drive and home arrival. Drives are in hours. The replay uses occupied-to-recheck dwell as deliberate wait and rejects routes whose driving durations cannot fit the approved clock.
- Supply only routes known to be qualified at the stop in `Recheck.continuations`, including a supported unconditional return. A fixed continuation ignores the forecast signal and takes the declared abort if its route is observably unavailable. Plan the abort outcome on its actual window. Route qualification, legal access, non-driving intervals, and proof of availability come from the caller. When a common legal stop or unconditional return lacks support, withhold that candidate and report the unresolved alternative in the enclosing Trip comparison.
- Freeze the snapshot-to-signal lookup and each action table before scoring. Each rule declares `stale`, `absent` and `uninformative` actions and may distinguish declared fresh signals. An unavailable desired action takes the qualified abort. Identical cutoff histories and route availability produce the same action under a given rule. The policy uses neither latent world IDs nor route payoff or drive amounts to choose.
- Retain `result.cases` as expanded [#745 `Case` tables](../margins/README.md) for integration, or consume `result.pooled.margins` directly. `result.choices[case][world_key, policy]` gives the signal, route availability and selected action for both fixed and contingent continuations. `result.pooled.same_stop` and `result.pooled.original` identify the candidate sets and any weakly best baselines that beat or tie every rival throughout the library. Read directed utility bounds from `margins.comparisons[policy, baseline].utility`. Use `by_case` for separate conditional examples. When a group has no uniformly best baseline, show the paired comparisons and leave the gain against a named best baseline unresolved. Use #745's `unresolved` argument to retain uncovered competitors and withhold a winner. Adapt the fractions and tuple keys to JSON in the calling layer.

This finite reference consumes declared synthetic joint cases and cannot infer their weights from calibration alone. It provides no fitted policy or field validation. Real route access and return evidence, joint destination updates and independent observing outcomes remain open.

## Offline rerun

From the repository root with Python 3.10 or later and the system time zone database.

```sh
python3 -B -m unittest poc.map.server.avalon.test_v4_adaptive poc.map.server.avalon.test_v4_margins poc.map.server.avalon.test_v4_worlds poc.map.server.avalon.test_v4_benchmarks poc.map.server.avalon.test_recheck_history poc.map.server.avalon.test_timeline_index -v
python3 -B -m unittest discover -s tests -v
git diff --check
```
