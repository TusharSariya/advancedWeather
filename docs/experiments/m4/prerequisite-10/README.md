# #10 combined trip comparison proof

2026-12-22. **Simulation only; zero field observations.** This local prerequisite
proof composes the existing #32 access classifier with #33 routing replay. It
makes no recommendation about actual access, ETA accuracy or forecast skill.
No network calls, paid reads, deployment or new provider inputs are required.

Predecessor evidence: [#32 report](../../32-access-evidence/README.md), delivered
by [PR #203](https://github.com/TusharSariya/advancedWeather/pull/203) and winter
follow-up [PR #208](https://github.com/TusharSariya/advancedWeather/pull/208);
[#33 report](../../33-trip-options/README.md), delivered by
[PR #236](https://github.com/TusharSariya/advancedWeather/pull/236). PR references
come from retained repository commit history, not a fresh remote review.

Run from the repository root:

```sh
python3 -B docs/experiments/m4/prerequisite-10/proof.py
python3 -B docs/experiments/32-access-evidence/check.py
python3 -B docs/experiments/32-access-evidence/check_winter.py
python3 -B docs/experiments/33-trip-options/proof.py
python3 -B docs/experiments/33-trip-options/integration.py
```

[proof.py](proof.py) asserts expected results, repeated-run equality and equality
with [trace.json](trace.json). The trace contains anonymous synthetic option IDs,
UTC joins and America/St_Johns readiness displays; no real origin or route is
included. Input is the retained #33 fixture, augmented with a synthetic reachable
alternative (60-minute drive each way). All options share the same scenario ID,
weather window, ten-continuous-minute goal and return deadline. Travel/setup
values are fixed assumptions, not measured distributions. Existing #33 weighted
arrival quantiles remain simulated planning summaries.

The clear interval is 01:30–01:50 UTC on January 10, 2027. Decision cutoff is
00:00 UTC, return deadline 04:30 UTC. The inland option takes 75 minutes driving
and 15 minutes setup, plus ten minutes packing and 75 minutes driving home.
Its occupied access interval is 01:15–02:00 UTC. For this bounded interface test,
missing parking permission is represented by #32's generic permission field;
this is not a complete component-level access implementation.

| Case | Expected and asserted actual | Consumer interpretation |
|---|---|---|
| Home / leave now / leave 15 minutes later / alternative | 20 / 20 / 5 / 20 usable minutes; true / true / false / true | Waiting misses the ten-minute goal in this scenario |
| 15-minute road delay | Five usable minutes, false | Delay changes a successful drive to a miss |
| Gate closes at 01:40 before complete exit | GATE_RETURN_BLOCKED; inland ineligible; alternative true | Exclude this planned visit; shorter visits need a separate evaluation |
| Return deadline 02:55 | Observing ends by 01:30; zero minutes, false | Return constraint defeats the inland goal |
| Unknown parking permission | UNKNOWN_ACCESS; inland null; alternative true | Withhold inland advice; seek confirmation |
| Expired / late access evidence | Stale / unknown; inland null | Neither establishes access at cutoff |
| Closure received at 00:10 | Unavailable at original cutoff; ineligible at 00:15 update | Retain original and updated decisions separately |
| Second drive begun at 01:40 | Alternative fails to rescue goal | A reachable initial alternative need not remain a viable fallback |

For #11, `paired` preserves scenario identity and null outcomes; unknown is not a
failure. `access_cases` retains specific upstream causes, while per-option
results retain routing reasons. For #12, show the original and updated decisions
with their receipt times; explain gate/return restrictions and request access
confirmation for null results. Do not turn simulated success weights into
calibrated percentages. The retained original is asserted unchanged after the
late update. The common future window is fixed throughout each comparison.

Acceptance mapping for #10:

- Both predecessor reports link executable evidence and separate simulation,
  dated public-source coverage and missing measurements. All five commands pass.
- The required integration cases, expected versus actual and insufficient
  evidence outcomes are asserted above and retained in the trace.
- The redacted trace provides downstream interpretation with explicit failure
  causes and nulls. The conclusion is limited to deterministic interface behavior.
- This report supplies the predecessor PR references and summary. No proposal or
  decision is changed. The epic must remain open pending owner reconciliation
  and any required validation; this local proof does not close it.

The existing #33 integration command also consumes #3 geometry and #4 terrain:
two separated six-minute intervals fail a continuous ten-minute goal, and coarse
terrain uncertainty remains unknown. This proof's 20-minute clear interval is
an explicit synthetic input, not a newly verified target/horizon calculation.
Real full-visit access, local obstruction clearance, weather/traffic correlation,
travel distributions and held-out skill remain unmeasured. The two real #32
candidates remain access-unknown. No measured baseline or held-out dates exist.
