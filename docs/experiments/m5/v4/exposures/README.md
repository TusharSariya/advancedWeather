# Dated exposure and recording policies

December 23, 2026 · [Issue #742](https://github.com/TusharSariya/advancedWeather/issues/742) · [Synthetic ridge example](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646171) · [v4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Run from the repository root with Python 3.10 or later and the system time zone database.

```sh
python3 -B -m unittest poc.map.server.avalon.test_v4_exposures -v
```

## Fixture results

| Synthetic ridge path | Longest uninterrupted run | Ten-minute continuous recording | Precommitted 600-second exposure starting at event opening |
|---|---:|---|---|
| Obstruction centered at 300.5 seconds | 899.4 seconds | Pass | Fail |
| Obstruction centered at 900.5 seconds | 900.4 seconds | Pass | Pass |
| Clearance common to both paths | 599.8 seconds | No common ten-minute interval | Fails on at least one path |

The two obstructions last 0.2 seconds each and fall between integer-second samples. The longest common run extends from second 300.6 to 900.4. A precommitted exposure can succeed on at most one path. Starting at event opening attains one pass in the equally weighted two-path fixture. A required contact at 300.5 seconds fails on the first path and passes on the second. A missing 20-second span splits guaranteed clearance into two runs of 590 seconds, with a possible run of 1,200 seconds. A 600-second goal is unresolved in that case.

The trigger fixture uses the same fallback start on two paths when updates arrive after the last check. The resulting exposure passes on one path and fails on the other. An observation received exactly at a check can trigger. An observation expiring exactly at that check cannot. Setup and pack-up clip the usable session, including a case that fits exactly.

## Interface for Trip replay

- Build a `Window` from offset-aware timestamps. `clearance(window, (path,), contacts=...)` evaluates one coherent path. Supply ordered, nonoverlapping `Segment` records whose endpoints give linearly interpolated `Margin` bounds for the same threshold. Zero passes. Omit masked spans, which remain unknown. The function locates each bound's zero crossings analytically and also cuts at segment ends and required contacts. It returns interval and contact outcomes as exact fractional second offsets from the common UTC event start.
- Span durations use the condition on the interior. An exact contact uses the segment starting at that instant when adjacent segments touch, and is unknown if the instant lies in a gap. The event end is exclusive for contact inputs. Within the event, an exact contact may occur at an exposure or recording boundary and must itself meet the threshold. A contact split alone preserves continuity if clearance remains supported.
- `Session` supplies an arrival-to-departure window within the event, with nonnegative setup and pack-up in seconds. `score_recording(clear, session, duration_seconds)` gives guaranteed and possible lengths for uninterrupted runs that cover the required contacts. The threshold yields pass, fail or unknown. A pass requires a certified run. A fail means that even the possible bound misses the goal.
- `choose_exposure(window, policy, observations)` takes an absolute fixed start or a `Trigger` with predeclared checks, signal, delay and optional fallback. At each check it uses the newest observed value among received records, with actual receipt inclusive and expiry exclusive. A newer stale record supersedes an older value. The returned history contains the records actually used at the checks, with stale and unavailable signals both represented as missing. Define the same rule on each coherent path before replay. `score_exposure(clear, session, duration_seconds, choice)` tests the chosen interval with overheads and required contacts. If no start was selected, the exposure goal fails.
- Keep Trip path IDs and weights with the caller and retain each path's outcome. Passing multiple paths to `clearance` computes common clearance for a diagnostic. The diagnostic's longest run answers whether a single interval could work across those paths. The individual recording outcomes answer whether each path has some usable run. Pointwise possible intervals provide an outer bound when a path has uncertain margins. Trip still needs shared constraints when completing uncertain outcomes.

The module assumes caller-supplied margin bounds cover each complete supported span. Hourly or integer-second samples alone cannot justify linear bounds. No margin fitting, route feasibility, provider input or observed success data were evaluated. The fixtures establish no local forecast skill, latency or calibrated trip probability. This issue supplies an offline scoring interface for future integrated Trip replay.
