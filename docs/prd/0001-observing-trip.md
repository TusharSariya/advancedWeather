# PRD 0001 · Is the drive worth it?

Current release requirements follow [ADR 0002](../decisions/0002-provider-fidelity.md), accepted December 22, 2026. Verify capture, cache, interpretation, rendering and offline replay against provider records. Field observations, forecast skill studies and calibration of trip outcomes are optional research. Research proposals below retain their historical context and do not create release prerequisites. Required real source records, quality flags, provenance, privacy and cost controls still apply.

**Draft for review** · Product owner review requested before committing to thresholds or a public release. [Vision](../vision.md) · [Technical proposal](../rfc/0001-replay.md) · [Integration epic](https://github.com/TusharSariya/advancedWeather/issues/455)

## User and decision

An observer in eastern Newfoundland has a limited evening, a particular target and equipment that takes time to deploy. A destination with a better cloud forecast may be worse by the time the telescope is ready. The observer wants to compare staying home, leaving now and leaving later, then understand why a choice could fail.

**First outcome** · Given a frozen evening and two illustrative locations, produce a comparison someone else can replay offline. The result should help a reviewer decide whether the advice is defensible. It does not authorize travel or establish forecast accuracy.

## What the observer supplies

- Decision time, possible departures, origin alias, candidate observing positions and a latest return time. Distinguish the latest end of observing from the time due home.
- Target and method. Detecting Jupiter visually, resolving detail in an image and recording a timed eclipse contact are different goals.
- Required usable interval, quality threshold, equipment, travel tolerance and setup, pack-up and cooldown assumptions. Mark any defaults the observer did not specify.

## First walkthrough

Use illustrative town-scale locations in St. John's and Whitbourne on 9 January 2027. Assume a 20:30 decision, 75 minutes each way, 15 minutes setup, ten minutes pack-up and a 01:00 return deadline. Assume home setup also takes 15 minutes. A ten-minute continuous view is required. The following **invented clear interval** is 22:00–22:20 at both places. The [Jupiter positions](../research/README.md) are independently calculated. Weather, access and driving times in this example are hypothetical.

| Option | Ready | Available clear time | Explanation |
|---|---|---|---|
| Stay home | 20:45 | 20 min | The observer can wait for the entire gap. |
| Drive at 20:30 | 22:00 | 20 min | A tie provides no extra observing time for the drive. |
| Drive at 20:45 | 22:15 | 5 min | Setup misses the first 15 minutes. The remaining gap is too short. |

If home is cloudy throughout that interval and everything else is unchanged, only the first drive succeeds. If the return deadline moves to 23:25, the latest end at the inland site becomes 22:00. Even perfect local conditions after that cannot rescue the drive. These examples test feasibility. A separate uncertain-weather case tests probability and ranking.

## Acceptance criteria

| ID | What the observer should be able to tell | How to check | Owner issues |
|---|---|---|---|
| R1 | Which target, method, time zone and success rule apply | Two six-minute gaps fail a ten-minute continuous goal but can meet ten accumulated minutes. Times cross local midnight correctly. | [18](https://github.com/TusharSariya/advancedWeather/issues/18), [19](https://github.com/TusharSariya/advancedWeather/issues/19), [34](https://github.com/TusharSariya/advancedWeather/issues/34) |
| R2 | When they could be ready and which options are reachable | Reproduce the three rows above. Exclude confirmed closures and flag unknown access. | [32](https://github.com/TusharSariya/advancedWeather/issues/32), [33](https://github.com/TusharSariya/advancedWeather/issues/33) |
| R3 | Where to look and what could block the view | Compare the same future times at both sites. Distinguish a terrain obstruction, cloud, unstable air and missing sky evidence. | [3](https://github.com/TusharSariya/advancedWeather/issues/3), [4](https://github.com/TusharSariya/advancedWeather/issues/4), [5](https://github.com/TusharSariya/advancedWeather/issues/5), [9](https://github.com/TusharSariya/advancedWeather/issues/9) |
| R4 | Whether travel improves the outcome | Show home and away side by side, gain in percentage points when supported, missed opportunities, usable time and travel cost. Include the tie and reversal examples. | [10](https://github.com/TusharSariya/advancedWeather/issues/10), [11](https://github.com/TusharSariya/advancedWeather/issues/11) |
| R5 | How fresh the evidence is and why advice may be unavailable | Reject a late forecast in a replay. Flag a forecast that expires before setup and say when to reassess. Unknown observations stay unknown. | [16](https://github.com/TusharSariya/advancedWeather/issues/16), [28](https://github.com/TusharSariya/advancedWeather/issues/28), [37](https://github.com/TusharSariya/advancedWeather/issues/37) |
| R6 | Whether a result is illustrative, uncalibrated or evaluated | Label the worked cases. Withhold a calibrated percentage when evidence is inadequate. A public example must reveal no private positions or restricted forecasts. | [35](https://github.com/TusharSariya/advancedWeather/issues/35), [37](https://github.com/TusharSariya/advancedWeather/issues/37), [39](https://github.com/TusharSariya/advancedWeather/issues/39) |

## Evidence before expanding

**Offline review** · A reviewer can reproduce the timeline, the alternative weather case, the return constraint and the uncertainty calculation with no credentials. Every result identifies its inputs and limits. Record disagreements before changing the fixtures.

**Optional research** · Compare with staying home, persistence and a nearby accessible alternative on held-out nights. Report paired wins and losses, abstentions, wasted kilometres, usable minutes, sample support and calibration by lead time. The benefit might be zero. Decide with the product owner what improvement justifies travel and what evidence justifies showing a percentage.

**Deferred** · Paid collection, persistent location tracking, a camera installation, automated alerts and a live navigation product. The later eclipse, aurora and deep-sky goals need their own success rules and evidence before inheriting results from the bright-planet trial.

## Open questions

- How much additional observing time or probability gain offsets another hour on the road? Compare the evidence in [Discussion 41](https://github.com/TusharSariya/advancedWeather/discussions/41).
- Which unknown access states should suppress a destination entirely? Capture the alternatives in [#32](https://github.com/TusharSariya/advancedWeather/issues/32).
- Can paired observations support comparisons outside airport sites? Review [Discussion 43](https://github.com/TusharSariya/advancedWeather/discussions/43) before committing to equipment.
