# Epic #1 combined predecessor proof

Executed 2026-12-22 against base `a574cfe83689ab2af0e8eaf560ddc6fde3c5c922`. This report combines existing simulated evidence. It does not establish real WeatherNext 3 access, availability, transfer costs, spatial accuracy or forecast skill. Real validation in #460 remains pending; keep the epic open while that required validation is outstanding.

## Inputs and reproduction

- [#14 budget worksheet](../../14-weather-read-budget/README.md), delivered in [PR #192](https://github.com/TusharSariya/advancedWeather/pull/192): proposed fields, synthetic sizing, unknown-cost refusal.
- [#15 local member reader](../../15-ensemble-reader/README.md), delivered in [PR #204](https://github.com/TusharSariya/advancedWeather/pull/204): Zarr fixture, member identity, readiness and decoded-chunk ceiling.
- [#197 summary routes](../../wn3-summary-comparison/README.md), [PR #200](https://github.com/TusharSariya/advancedWeather/pull/200): simulated route equivalence, summary/member boundary and incomplete-result refusal.
- [#198 transport model](../../wn3-transfer-pilot/README.md), [PR #201](https://github.com/TusharSariya/advancedWeather/pull/201): simulated bounded ranges, generation checks, retries and reconciled ledger.

Run from repository root with an already installed environment matching the reader's [requirements](../../15-ensemble-reader/requirements.txt):

```sh
/tmp/aw15-py313/bin/python -B docs/experiments/m4/prerequisite-1/check.py
git diff --check
```

The interpreter path records this execution; an equivalent existing environment can replace it. No installation or external request is part of reproduction. [check.py](check.py) reruns the four predecessor checks, copies the original reader check into a temporary directory to contain its regenerated example, then writes [trace.json](trace.json). Temporary Zarr stores are deleted. Socket connections are forbidden during execution. No credentials, cloud metadata or paid data are used.

## Combined case and acceptance evidence

The decision is 2026-12-20 15:00 UTC. Two illustrative Avalon sites request the same 72 hourly positions from that instant through 2026-12-23 14:00 UTC, inclusive (a 72-hour half-open window). The unprocessed 12:00 initialization is excluded; the complete 06:00 run covers only 48 lead hours. The 00:00 long run supplies the entire window. This is an hourly extension of the original reader's sparse 0/24/72-hour check, which is also rerun.

| Case | Expected and observed result |
|---|---|
| Complete long run, newer short and incomplete runs | Select 00:00 initialization; 27,648 rows across 64 members, 72 times, two sites and three fields |
| Exact decoded-work ceiling | 331,776 bytes accepted; 432 site/time/field payload reads |
| Identical crop, ceiling 331,775 bytes | Reject before any additional payload read |
| Long run marked incomplete | No eligible coverage; reject before payload |
| Long-run availability unknown | Insufficient evidence; reject before payload |
| Unknown transfer bound in #14 gate | Reject; zero callback calls |
| Consumer join | 13,824 paired keys; both sites share member, UTC, run and units |

The trace records inputs, actual error messages, selected run, ceiling and two redacted synthetic example rows. Consumers #23/#35 (and regional fog/trip work #5/#11) group by `(provider, run, sample, valid, quantity)` and pair the `site` entries. Preserve release and availability separately, use `missing` rather than treating null as zero, and retain requested versus selected coordinates. UTC is the join basis; local presentation uses America/St_Johns. The original checks additionally cover missing members, all-NaN values, valid zero, axes, coordinate reversal and field domains.

## Limits and handoff

These are executed tests of synthetic code, not measurements from the provider. The reader covers only three fields of the eight-field proposal and uses a coarse unsharded grid. Its decoded-work ceiling counts repeated local chunk decodes; it is neither encoded transfer cost nor peak RSS. The #14 worksheet and #198 transport guard are independently checked components, not an integrated remote reader. No production request is authorized by their successful simulation. The summary-route check does not create coherent member trajectories.

Actual compressed sizes, provider coordinates, codec/shard behavior, generation pinning, availability and billing remain missing. Unknown evidence fails closed in the demonstrated cases. No calibration, baseline forecast skill, held-out dates or field observations are available. No proposal or decision record changes are made. The deliverable supplies reproducible combined fixture evidence and consumer interpretation; #460 must establish the separately authorized real-source evidence before stronger conclusions or epic closure.
