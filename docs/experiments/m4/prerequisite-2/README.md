# Epic #2 combined prerequisite evidence

Offline integration checked 22 December 2026, against base `a574cfe`. This combines the proposed [#16 time contract](../../16-snapshot-time/README.md) delivered in [PR #48](https://github.com/TusharSariya/advancedWeather/pull/48) and the [#17 coverage audit](../../17-visibility-audit/README.md), refreshed in [PR #207](https://github.com/TusharSariya/advancedWeather/pull/207) and followed up in [PR #210](https://github.com/TusharSariya/advancedWeather/pull/210). No proposal or decision is changed. The original 13-station baseline remains unchanged.

Run from the repository root:

```sh
python3 -B docs/experiments/m4/prerequisite-2/check.py
python3 -B docs/experiments/16-snapshot-time/proof.py
python3 -B docs/experiments/17-visibility-audit/proof.py
python3 -B docs/experiments/17-visibility-audit/archive_check.py
```

The four integration tests compare the actual output to [trace.json](trace.json), using the existing #16 selector and #17 comparison CSV. Inputs A, B and O come directly from [the synthetic time examples](../../16-snapshot-time/examples.json). The retained CSV is measured historical coverage; the replay, receipt times and proxy outcome are simulated. No new retrieval, cloud request, private coordinate, credential or raw observation is used. Cost is zero; no refresh or retention service is created.

| Acceptance case | Expected and actual result |
|---|---|
| Reconstruct departure before delayed correction | At 00:00 UTC A selected, exclusions empty; display January 9 at 20:30 in America/St_Johns |
| New decision when correction arrives | At 00:10 UTC B selected, A superseded; equality is eligible |
| Replay the same decision after correction and later report | Frozen A manifest yields byte-identical canonical JSON for selected ID and exclusions |
| Later station-style outcome | Synthetic O received at 02:10 for 02:00 validity attaches only to evaluation; at 03:00 selection remains B and O is excluded as outcome-only |
| Missing versus failed proxy | Missing or unusable value is unknown; synthetic 0.5 km fails the explicit toy 1 km threshold, while trip outcome remains unknown |
| Insufficient evidence | Unknown receipt selects nothing with `unknown_receipt`; later unknown-receipt metadata changes an unrestricted scan's exclusions, demonstrating why the frozen manifest is required |
| Reproducible child evidence | Both reports above label synthetic, measured and missing evidence and provide offline checks |
| Redacted downstream output | Compact synthetic trace includes cutoff, manifest identity, record IDs, exclusions, coverage and withheld calibration output |

The integration deliberately uses the selector's documented single validated slot precondition. The observation O is the existing fictional observation fixture, not a fetched airport measurement. Its proxy value is an explicit test-only attachment. No real station's 2026 record is joined to a fictional 2027 departure. Manifest bytes in this test cover selected IDs and exclusions, not an implemented durable archive or storage integrity guarantee.

For #23, pass the unchanged comparison CSV and its source report alongside the trace: 13 stations, 1,437 QC-usable visibility hours, 11 stations with no usable visibility. The two airports are candidate horizontal visibility label sites pending threshold and instrument review. Missing visibility never means clear conditions. Directional camera, visual and telescope outcomes remain unknown; airport proxy failure cannot establish an unvisited headland trip failure.

For #35, pass decision cutoff, immutable manifest reference, eligible forecast IDs, exclusion reasons and separately timed evaluation evidence. This example has zero eligible observed trip labels and withholds a calibrated percentage. The audit counts are coverage counts, not calibration samples. The [paired-outcome requirements](../../34-paired-outcomes/README.md) still require independent paired labels, held-out nights, frozen policy, baseline comparisons and measured reliability before percentage claims.

All listed fixture cases pass without fallback to guessed weather. Unsupported receipt evidence produces no selection; missing proxy evidence produces unknown. Remaining gaps are real ingestion and complete-receipt evidence, durable manifest persistence, provider rights enforcement, instrument validation, local trip outcomes and measured forecast skill. This proof establishes the narrow offline selection/coverage boundary only. Keep the epic open until the orchestrator reconciles acceptance evidence and the owner authorizes closure; no GitHub publication or closure is performed here.
