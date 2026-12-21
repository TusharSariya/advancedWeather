# Paired trip outcomes: proposed statistic v1

Dated evidence: 2026-12-21. [Issue #34](https://github.com/TusharSariya/advancedWeather/issues/34), parent [#11](https://github.com/TusharSariya/advancedWeather/issues/11). Synthetic local arithmetic only; no fitting, field observations or measured forecast skill. Inputs are the issue's invented counts and the proposed [replay](../../rfc/0001-replay.md). Zero paid requests, downloads, deployment or retention of personal data.

The unit is one decision and shared scenario with paired home/away outcomes under the same frozen target, equipment and method. Later observational evaluation uses paired decisions grouped by night/storm, not ensemble members as independent observations. The [versioned dictionary](outcome-dictionary-v1.md) defines timing, outcomes and records. [Example rows](examples.csv) illustrate separate causes and methods; the two aurora rows describe the same hypothetical interval where a sensitive camera detects emission but the observer fails the visual rule. They are separate labels, not two independent trials. Jupiter detail is not inferred from detection.

## Scoring table and equations

[Input CSV](paired.csv) stores four compressed groups representing 100 unit-weight scenarios, not four independent nights.

| Away / Home | Success | Failure | Total |
|---|---:|---:|---:|
| Success | 43 | 24 | 67 |
| Failure | 9 | 24 | 33 |
| Total | 52 | 48 | 100 |

Let w_i be nonnegative finite shared weights, A_i and H_i binary trip outcomes, W = sum w_i. With all outcomes known:

- Away score = sum(w_i A_i)/W = 67/100; home = sum(w_i H_i)/W = 52/100.
- Gain in percentage points = 100 sum(w_i(A_i-H_i))/W = +15.
- Rescue = sum(w_i A_i(1-H_i))/W = 24/100; loss = sum(w_i H_i(1-A_i))/W = 9/100. Difference equals gain as a fraction. Counts equal weights only in this equal-weight fixture.
- Rescue conditional on home failure = 24/48 = 1/2, a different denominator from unconditional rescue.
- Given timely setup T_i=1, success = sum(w_i T_i A_i)/sum(w_i T_i). Eight on-time trips and six successes among ten give 6/10 overall and 6/8 conditional. No eligible weight means undefined, never zero.

Travel/setup failure remains in the overall trip denominator. Weather-only evaluation excludes unsupported weather labels and reports excluded weight. Unknown setup status cannot silently enter a conditional denominator: report known eligible weight, unknown weight and bounds separately. Infeasible options established before decision are identified separately; do not mix a changed candidate population into the same estimand.

With missing paired outcomes report complete-case rates on known-pair weight W_C and coverage W_C/W, explicitly labelled descriptive and potentially selection-biased. Do not present these as full-population rates. Keep W fixed for bounds: replace each unknown A or H by [0,1]; gain lower is sum(w_i(A_low-H_high))/W and upper is sum(w_i(A_high-H_low))/W. Multiply by 100 for percentage points. A taken success with unknown home gives [0,+1] per unit, a known home success with unknown away gives [-1,0], and both unknown give [-1,+1]. In 100 equal cases, one both-unknown pair widens gain by one point either way around the known contribution. No full weight means undefined. Bounds are logical missing-data bounds, not confidence intervals.

Report travel minutes, extra kilometres and usable minutes alongside these results. For example an invented 150-minute round trip for 20 usable minutes versus home with zero travel and 20 usable minutes has zero usable-time gain and 150 added travel minutes. Do not infer those costs from the outcome counts or credit Jupiter's rising during travel as a destination advantage.

## Reproduction and acceptance evidence

Run from repository root:

```sh
python3 -B docs/experiments/34-paired-outcomes/check.py
```

Observed on 2026-12-21: both PASS lines; expected 67/100 away, 52/100 home, +15 pp, 24 rescues and 9 losses. [Runnable checks](check.py) also verify sign reversal, equal-child weight conservation, unequal weights, 6/10 versus 6/8, zero eligible weight, missing-alternative bounds and separate equipment/visual labels. Negative cases reject invalid weights and labels, fail two six-minute intervals separated by a known gap, and fail an interval shortened by readiness. Adjacent intervals can merge only because evidence is continuous. A skipped trip remains unknown without independent evidence.

These checks validate fixture arithmetic and proposed semantics, not real observational detectability. Baseline is the supplied hand-calculated table; sample is 100 invented scenario weights and six illustrative label rows, with no observed nights, held-out dates or estimated uncertainty. Public external catalogues are not needed for this bounded statistic definition.

## Handoff and remaining evidence

For #11, carry paired IDs/weights, complete-case coverage, full-weight bounds, continuous intervals and separate costs into the combined trace. Shared implementation and interfaces remain proposals; no shared code changed.

Before #35 calls any percentage calibrated, it must show compatible independent paired labels, a rule frozen before outcomes, decision-time forecast availability, missingness/selection accounting, sample counts and season/site/lead/method coverage. Training, recalibration and evaluation must use separate dates with whole nights/storms held out; test the full chosen-site policy against home, nearby alternatives, persistence and raw scores. Report reliability and proper scores with uncertainty grouped by night/storm and sufficient support for the claimed population. Member counts are not observational sample sizes. No threshold for sufficient field support is established here; real observations, quality protocol validation and calibration evidence remain pending.
