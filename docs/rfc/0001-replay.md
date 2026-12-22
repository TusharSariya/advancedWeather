# RFC 0001 · Replay an observing decision across sites

Current release requirements follow [ADR 0002](../decisions/0002-provider-fidelity.md), accepted December 22, 2026. Verify capture, cache, interpretation, rendering and offline replay against provider records. Field observations, forecast skill studies and calibration of trip outcomes are optional research. Research proposals below retain their historical context and do not create release prerequisites. Required real source records, quality flags, provenance, privacy and cost controls still apply.

**Draft for review** · [PRD 0001](../prd/0001-observing-trip.md) · [Architecture overview](../architecture.md) · [Existing time rule](../decisions/0001-forecast-availability.md)

## Decision requested

Should the first comparison use an offline set of versioned inputs and shared scenarios for home, drive and delay? The key trade-off is between a simple comparison that can be audited and the extra inputs needed to preserve dependencies between travel, clouds and outcomes. Neither a deployment target nor a database choice is requested.

## Alternatives

| Approach | Useful property | Failure to test | Proposed use |
|---|---|---|---|
| Compare the latest cloud percentage at each destination | Fast and cheap, works with limited inputs | Confuses the forecast at departure with the sky at setup. Two sites can have the same average with different clear intervals. | Baseline only |
| Multiply separate arrival, cloud and event probabilities | Simple component estimates | Shared weather can delay travel and obstruct the target. Repeated cloudy minutes are correlated. | Diagnostic sensitivity case |
| Replay paired, time-aligned scenarios | Reveals away-only wins and losses, preserves common inputs and supports a decision trace | Requires more data, careful weights and explicit handling of unsupported alternatives | Proposed first offline design |
| Train a direct model from trip logs | Can eventually learn observer-specific preferences | Most skipped destinations have no observed outcome. A small, self-selected history can reward bad choices. | Reconsider after the paired pilot |

## A concrete input

The excerpt below is a synthetic test case. Site aliases refer to the two illustrative coordinates in [the worked example](../research/README.md). Time values with offsets are instants. Durations are minutes.

```json
{
  "schema_version": 1,
  "decision_id": "jupiter-demo-01",
  "as_of": "2027-01-10T00:00:00Z",
  "display_zone": "America/St_Johns",
  "return_by": "2027-01-10T04:30:00Z",
  "goal": {"target": "Jupiter", "mode": "visual", "continuous_minutes": 10},
  "options": [
    {"id": "home", "site": "coast", "start": "2027-01-10T00:00:00Z", "out": 0, "setup": 15, "pack": 10, "return": 0},
    {"id": "now", "site": "inland", "start": "2027-01-10T00:00:00Z", "out": 75, "setup": 15, "pack": 10, "return": 75},
    {"id": "later", "site": "inland", "start": "2027-01-10T00:15:00Z", "out": 75, "setup": 15, "pack": 10, "return": 75}
  ],
  "test_visible_interval_utc": ["2027-01-10T01:30:00Z","2027-01-10T01:50:00Z"]
}
```

This interval is supplied directly to test the timing calculation. A later integration test replaces it with simultaneous sightline and atmospheric evidence. It cannot be inferred at minute resolution from an hourly global forecast alone.

## Contracts to review

| Boundary | Required behaviour | Owner |
|---|---|---|
| Decision → source selection | Log the original cutoff and selected snapshot IDs. Reject a revision received after the cutoff. Document how to treat missing publication metadata. | [#16](https://github.com/TusharSariya/advancedWeather/issues/16) |
| Source selection → weather | Estimate reads before fetching. Return units, grid, valid times, readiness, model family, run and member. Keep missing values distinct from zero cloud. | [#14](https://github.com/TusharSariya/advancedWeather/issues/14), [#15](https://github.com/TusharSariya/advancedWeather/issues/15) |
| Target → site | UTC, true bearing, elevation convention and observer height must agree with the terrain reference. Return clear, blocked or unresolved for each sector. | [#18](https://github.com/TusharSariya/advancedWeather/issues/18), [#20](https://github.com/TusharSariya/advancedWeather/issues/20), [#21](https://github.com/TusharSariya/advancedWeather/issues/21) |
| Route → interval | Include access, walking, setup, teardown and return deadline. Preserve the comparison at home for the same future sky. | [#32](https://github.com/TusharSariya/advancedWeather/issues/32), [#33](https://github.com/TusharSariya/advancedWeather/issues/33) |
| Interval → result | Keep the outcome, reason, evidence status and weight for every option. Distinguish missing labels and actual failures. | [#34](https://github.com/TusharSariya/advancedWeather/issues/34), [#35](https://github.com/TusharSariya/advancedWeather/issues/35) |

## Proposed evaluation

1. Freeze the decision, permitted snapshots, configuration, source quality, random seed if used and code revision. Preserve forecast validity for each candidate's window separately from availability at the decision.
2. Create a common scenario for the region. Keep a model member intact across sites, variables and times. Draw conditional delays and cloud timing perturbations within that scenario. A member divided into several draws retains its original total weight. Never join different providers solely on a member number.
3. For each option compute `ready = start + out + setup` and `end = return_by − return − pack`. For the fixture, walking and parking are included in out. In the full model retain them separately. Intersect [ready, end) with the target and quality windows. Merge overlaps before scoring. Treat point contacts as events with their own time rule.
4. Distinguish infeasible, observed failure, success and unknown. A confirmed closure removes an option before ranking. A late arrival inside a feasible trip is a possible failure. Unknown access requires confirmation. A missing measurement cannot establish failure.
5. Return each option's achievable minutes, limiting reason, source ages, uncertainty and paired comparison with home. Preserve raw model scores separately from calibrated estimates. Use a new decision ID on refresh.

### Timing test for R1–R3

With the supplied clear interval the three options have 20, 20 and 5 usable minutes. Only the first two meet the ten-minute rule. An equal result gives the drive no advantage. If the drive is delayed 15 minutes, the immediate departure also fails. A new forecast received at 00:10 UTC cannot change the original decision.

### Paired outcomes for R4–R6

Use a separate illustrative fixture of 100 equally weighted scenarios. There are 43 both-successes, 24 away-only, 9 home-only and 24 neither. Return 67/100 away, 52/100 home and 15 percentage points of raw gain. Report 24 rescues and 9 losses beside the difference. Do not print this as a forecast for Newfoundland.

With incomplete labels, show the number of comparable cases and the range of outcomes still compatible with the missing evidence. If both results are unknown in one of 100 equal-weight scenarios, that scenario's contribution to the gain can span −1 to +1 percentage point. If one result is known the bounds narrow. Never silently renormalize missing cases or score a skipped trip as a failure.

## How to challenge this proposal

- **Data availability** · [Discussion 44](https://github.com/TusharSariya/advancedWeather/discussions/44) compares replay coverage with transfer costs. Use synthetic or permitted fixtures, avoid paid reads and preserve the source terms with every snapshot.
- **Physical fidelity** · [Discussions 40](https://github.com/TusharSariya/advancedWeather/discussions/40) and [42](https://github.com/TusharSariya/advancedWeather/discussions/42) test marine fog and the difference between an overhead cell and a slanted ray. Remove each correction in turn and compare the decisions.
- **Decision value** · [Discussion 41](https://github.com/TusharSariya/advancedWeather/discussions/41) asks which baselines should win. [Discussion 43](https://github.com/TusharSariya/advancedWeather/discussions/43) tests whether unvisited sites can be observed independently.
- **Failure policy** · Review a missing publication time, an inaccessible site and a forecast expiring before arrival. Identify exactly what to display and when to withhold a ranking.

## Disposition and fallback

The [M4 integration epic](https://github.com/TusharSariya/advancedWeather/issues/455) owns the provider trace. The first review should use the five independent investigations in the [roadmap](../roadmap.md). A maintainer should record unresolved differences, disposition and any accepted shared contract in an ADR. Keep later field validation separate from approval to prototype.

If the proposed pairing cannot be supported, retain deterministic timing and horizon comparisons. Show missing evidence explicitly. If a new correction underperforms, retain its dated evaluation and revert to the simpler baseline. No service migration or new cloud resources are needed for this review.
