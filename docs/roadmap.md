# Planning roadmap

Current release requirements follow [ADR 0002](decisions/0002-provider-fidelity.md), accepted December 22, 2026. Verify capture, cache, interpretation, rendering and offline replay against provider records. Field observations, forecast skill studies and calibration of trip outcomes are optional research. Research proposals below retain their historical context and do not create release prerequisites. Required real source records, quality flags, provenance, privacy and cost controls still apply.

Every epic links to its two GitHub sub-issues. The [public issue list](https://github.com/TusharSariya/advancedWeather/issues) tracks completion. The maintainer's [planning table](https://github.com/users/TusharSariya/projects/1/views/1), [task board](https://github.com/users/TusharSariya/projects/1/views/2) and [ready queue](https://github.com/users/TusharSariya/projects/1/views/4) require project access.

## First five investigations

Start with the [product walkthrough](prd/0001-observing-trip.md) and [proposed replay](rfc/0001-replay.md). These five work packages have independent inputs. [The orchestrator](orchestration.md) presents each separately for owner approval before assigning it. Listing them here grants no permission to start. The first three are ready specifications. The last two are research questions with bounded deliverables. Leave the deployment stack and spending decisions open.

| Work package | Result to review | First failure to catch |
|---|---|---|
| [#16 · Snapshot time](https://github.com/TusharSariya/advancedWeather/issues/16) | A schema and decision-time examples | A revised forecast sneaks into an earlier replay |
| [#18 · Jupiter geometry](https://github.com/TusharSariya/advancedWeather/issues/18) | A two-site reference across local midnight | Reversed longitude or a time-zone error changes where to look |
| [#34 · Trip success](https://github.com/TusharSariya/advancedWeather/issues/34) | An outcome dictionary and paired comparison | Treating an unobserved alternative as a failure |
| [#14 · Weather costs](https://github.com/TusharSariya/advancedWeather/issues/14) | A dry estimate for point and area reads | A small request crosses a chunk boundary or exceeds the example budget |
| [#20 · Terrain coverage](https://github.com/TusharSariya/advancedWeather/issues/20) | Actual terrain and surface pixel evidence in two regions | A catalogue footprint masks missing data or an incompatible datum |

### Review before assigning follow-ups

1. Check that the two positions, coordinate order, UTC instants, height conventions and success rules agree. Keep public test locations separate from verified observing sites.
2. Use the results to review the open [RFC](rfc/0001-replay.md). Assign a specific interface mismatch to the issue that owns it and record any durable decision in the [ADR index](decisions/README.md).
3. Start a follow-up only when its required inputs exist, or use explicitly synthetic fixtures for independent parts. [#455](https://github.com/TusharSariya/advancedWeather/issues/455) owns the M4 provider replay. An offline walkthrough can pass before the field study is ready. Keep the claim of measured skill open until independent evidence exists.

## Work by priority

P0 establishes the evidence and geometry for a first comparison. P1 tests the value of regional detail and turns that comparison into a trip recommendation. P2 covers the interface and field expansion. Early research can proceed across priorities, especially planning for paired observations.

| Priority | Epic | First task | Follow-up |
|---|---|---|---|
| P0 | [#1 Read coherent WeatherNext 3 forecasts for eastern Newfoundland](https://github.com/TusharSariya/advancedWeather/issues/1) | [#14 Specify the WeatherNext regional extract and cost ceiling](https://github.com/TusharSariya/advancedWeather/issues/14) | [#15 Preserve member identity and run readiness in the Zarr reader](https://github.com/TusharSariya/advancedWeather/issues/15) |
| P0 | [#2 Preserve forecasts and observations as they were available at departure](https://github.com/TusharSariya/advancedWeather/issues/2) | [#16 Define a time and provenance contract for forecast snapshots](https://github.com/TusharSariya/advancedWeather/issues/16) | [#17 Audit historical observations and missing visibility fields](https://github.com/TusharSariya/advancedWeather/issues/17) |
| P0 | [#3 Compute observing windows for each astronomical target](https://github.com/TusharSariya/advancedWeather/issues/3) | [#18 Verify topocentric tracks against the January Jupiter example](https://github.com/TusharSariya/advancedWeather/issues/18) | [#19 Define event windows and instrument-specific success tests](https://github.com/TusharSariya/advancedWeather/issues/19) |
| P0 | [#4 Resolve local horizons from terrain, buildings and trees](https://github.com/TusharSariya/advancedWeather/issues/4) | [#20 Check LiDAR coverage and vertical datums on both sides of the Avalon](https://github.com/TusharSariya/advancedWeather/issues/20) | [#21 Build and validate a 360° horizon mask](https://github.com/TusharSariya/advancedWeather/issues/21) |
| P0 | [#5 Estimate coastal fog and cloud risk with Canadian forecasts](https://github.com/TusharSariya/advancedWeather/issues/5) | [#22 Verify HRDPS cloud and visibility fields against live metadata](https://github.com/TusharSariya/advancedWeather/issues/22) | [#23 Measure the value of coastline and marine air predictors](https://github.com/TusharSariya/advancedWeather/issues/23) |
| P1 | [#6 Track cloud motion and fog in the final hours before arrival](https://github.com/TusharSariya/advancedWeather/issues/6) | [#24 Align GOES-East scans with local observing directions](https://github.com/TusharSariya/advancedWeather/issues/24) | [#25 Backtest cloud motion against persistence](https://github.com/TusharSariya/advancedWeather/issues/25) |
| P1 | [#7 Predict sky brightness in the target direction](https://github.com/TusharSariya/advancedWeather/issues/7) | [#26 Map VIIRS light sources and local glare by bearing](https://github.com/TusharSariya/advancedWeather/issues/26) | [#27 Test Moon, snow and aerosol corrections for deep-sky imaging](https://github.com/TusharSariya/advancedWeather/issues/27) |
| P1 | [#8 Forecast aurora visibility after the drive](https://github.com/TusharSariya/advancedWeather/issues/8) | [#28 Determine how much aurora forecast lead remains at arrival](https://github.com/TusharSariya/advancedWeather/issues/28) | [#29 Project auroral emissions through the visible sky](https://github.com/TusharSariya/advancedWeather/issues/29) |
| P1 | [#9 Model telescope seeing, transparency and equipment limits](https://github.com/TusharSariya/advancedWeather/issues/9) | [#30 Find a current seeing benchmark and flag stale astronomy feeds](https://github.com/TusharSariya/advancedWeather/issues/30) | [#31 Separate atmospheric blur from focus, tracking and dew](https://github.com/TusharSariya/advancedWeather/issues/31) |
| P1 | [#10 Compare reachable sites with staying home or leaving later](https://github.com/TusharSariya/advancedWeather/issues/10) | [#32 Specify access and travel-time evidence for candidate sites](https://github.com/TusharSariya/advancedWeather/issues/32) | [#33 Compare time-dependent routes and fallback choices](https://github.com/TusharSariya/advancedWeather/issues/33) |
| P1 | [#11 Calibrate trip success and validate destination recommendations](https://github.com/TusharSariya/advancedWeather/issues/11) | [#34 Define success labels and paired trip evaluation](https://github.com/TusharSariya/advancedWeather/issues/34) | [#35 Evaluate calibration on unseen nights, sites and storms](https://github.com/TusharSariya/advancedWeather/issues/35) |
| P2 | [#12 Design a departure recommendation that explains uncertainty](https://github.com/TusharSariya/advancedWeather/issues/12) | [#36 Prototype a trip comparison with clearly marked example data](https://github.com/TusharSariya/advancedWeather/issues/36) | [#37 Design failure states and a privacy-safe trip record](https://github.com/TusharSariya/advancedWeather/issues/37) |
| P2 | [#13 Plan paired coastal and inland observations](https://github.com/TusharSariya/advancedWeather/issues/13) | [#38 Design a two-site observing pilot and consent plan](https://github.com/TusharSariya/advancedWeather/issues/38) | [#39 Validate sky camera labels against stars and observer logs](https://github.com/TusharSariya/advancedWeather/issues/39) |

## Workflow

**Research → Backlog → Ready → In Progress → Validation → Done**

Research resolves a specific uncertainty. Backlog items need scope or prerequisites. Ready items have a clear test and no open blockers. Move work to Validation with a PR and reproducible evidence. Follow the [review and closure steps](orchestration.md#review-merge-and-close) after validation. Effort is relative to the task, from a bounded check (S) through one component (M) to integration or field work (L).

## Open research questions

- [Can we forecast coastal fog well enough to justify an inland drive?](https://github.com/TusharSariya/advancedWeather/discussions/40)
- [Which benchmark would prove the trip advice helps?](https://github.com/TusharSariya/advancedWeather/discussions/41)
- [How should we model clouds between the observer and a low target?](https://github.com/TusharSariya/advancedWeather/discussions/42)
- [Would two all-sky cameras change our site recommendations?](https://github.com/TusharSariya/advancedWeather/discussions/43)
- [Which data should we cache to bound processing costs?](https://github.com/TusharSariya/advancedWeather/discussions/44)

Move a settled choice into a [decision record](decisions/README.md). Keep dated results in the [experiment log](experiments/README.md).
