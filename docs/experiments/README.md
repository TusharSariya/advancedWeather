# Experiment log

Current release requirements follow [ADR 0002](../decisions/0002-provider-fidelity.md), accepted December 22, 2026. Verify capture, cache, interpretation, rendering and offline replay against provider records. Field observations, forecast skill studies and calibration of trip outcomes are optional research. Research proposals below retain their historical context and do not create release prerequisites. Required real source records, quality flags, provenance, privacy and cost controls still apply.

## Optional proposed experiment · Does the drive help?

**Status** · Design only. No local success rate has been established.

Compare a coastal and an inland observer aiming at the same bright planet. Start with the [January Jupiter positions](../research/README.md) to verify timing. Then use paired observed nights to test forecasts. Define an uninterrupted interval, image-quality threshold, equipment and return deadline before looking at outcomes.

| Step | Evidence to retain |
|---|---|
| Freeze inputs | Decision time, accessible sites, travel assumptions, issue times, snapshots and target track |
| Predict | Paired scenario scores, recommendation, expected usable minutes, confidence limits and reasons to abstain |
| Observe | Sky sectors and instrument logs for both sites, delays, rejected frames, downtime and unknown outcomes |
| Evaluate | Away-only and home-only successes, missed trips, extra kilometres, calibration by lead time and uncertainty by night |

Use whole later nights and storms for evaluation. Hold out locations where possible. Compare the selected option with staying home, nearby alternatives, persistence and raw ensembles. Never count a missing camera or an unvisited site as an observed failure.

## Integration evidence

[Issue 455](https://github.com/TusharSariya/advancedWeather/issues/455) owns the M4 integration. #474 and #475 provide the walkthrough and release evidence. Link the selected inputs, timing table, eligible windows and paired outcome calculation to the [PRD checks](../prd/0001-observing-trip.md). Document the alternate result when a forecast arrives late or a position lacks visibility evidence. If there is no observed outcome, record a reproducible fixture and any optional field study separately.

For Milestone 6 (plan future astronomical events and make live V4 trip decisions in Avalon), see the [M6.7 walkthrough and release evidence](m6/7/3/README.md) and the [M6.7 epic release index](m6/7/README.md).

For Milestone 7 (Island of Newfoundland 1-year archive, retention governance, live sync, backtest and report), see the [M7 report and live `$0` verification](m7/README.md), the [M7.1.2 retention and source audit](m7/audit/README.md) and [ADR 0003](../decisions/0003-archive-retention.md).

## Recording a result

For a ticket, start at the path in its body, such as `docs/experiments/18-jupiter-track/README.md`. Create it when the work starts. Keep reproducible checks and small permitted fixtures beside it. Use `YYYY-MM-DD-short-name.md` for dated runs within that folder. Use the README to summarize what is verified and link each run. Include the issue, hypothesis, baseline, data period, rights, version identifiers, replay command, exclusions, sample counts, results, uncertainty and next decision. Link relevant [decision records](../decisions/README.md). Keep private inputs outside the public repository.
